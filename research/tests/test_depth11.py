"""Offline checks of Stockfish output, rating-independent sampling and paired scores."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import replay_depth11 as replay
import score_depth11 as score
import search_depth11 as study
from threshold_depth11 import disputed


def fake_engine(lines):
    proc = SimpleNamespace(stdout=iter(lines))
    return SimpleNamespace(
        proc=proc, send=lambda s: setattr(proc, "commands", s), read_until=lambda token: proc.stdout
    )


def test_depth11_search_uses_fresh_nnue_and_only_complete_lines():
    status = f"info string NNUE evaluation using {study.NET} enabled"
    before = "info depth 10 multipv 1 score cp 10 pv b1c3"
    second = "info depth 11 multipv 2 score mate -3 pv c2c4"
    best = "info depth 11 multipv 1 score cp 40 pv e2e4"
    done = "bestmove e2e4"
    legal = {"e2e4", "c2c4"}
    engine = fake_engine([status, before, second, best, done])
    result, _ = study.search(engine, "position", 20, "fast", legal)
    assert study.convert(result) == [["e2e4", 40, None], ["c2c4", -10000, 3]]
    assert engine.proc.commands.splitlines() == [
        "setoption name MultiPV value 20",
        "ucinewgame",
        "position fen position",
        "go depth 11",
    ]
    for output in [
        [status, best, done],
        [status, best, second.replace("c2c4", "e2e4"), done],
        [status, best, second.replace("c2c4", "a1a8"), done],
        [status, best, second, "bestmove c2c4"],
        ["info string classical evaluation enabled", best, second, done],
    ]:
        with pytest.raises(ValueError):
            study.search(fake_engine(output), "fen", 20, "fast", legal)


def test_followup_checks_only_reviewed_decisions_crossing_ten_points():
    original = [
        dict(own=True, cost=0.15),
        dict(own=False, cost=0.14),
        dict(own=True, cost=0.1),
        dict(own=True, cost=0.125),
    ]
    changed = [r | dict(cost=c) for r, c in zip(original, [0.05, 0.06, 0.101, 0.105], strict=True)]
    assert disputed(original, changed) == [2]
    fake = fake_engine(
        [
            "info string NNUE evaluation using nn-5af11540bbfe.nnue enabled",
            "info depth 14 multipv 1 score cp 50 pv e2e4",
            "bestmove e2e4",
        ]
    )
    result, _ = study.search(fake, "fen", 1, "nnue", {"e2e4"}, depth=14)
    assert result == [["e2e4", "cp", 50]]
    assert fake.proc.commands.endswith("go depth 14")


def test_mate_has_no_candidate_but_requires_evaluator_confirmation():
    engine = fake_engine(["info string classical evaluation enabled", "bestmove (none)"])
    moves, _ = study.search(engine, "fen", 1, "classical", set())
    assert moves == []
    assert engine.proc.commands.endswith("go depth 12")
    with pytest.raises(ValueError):
        study.search(fake_engine(["bestmove (none)"]), "fen", 1, "classical", set())


def test_browser_receives_only_the_requested_candidate_list(tmp_path, monkeypatch):
    monkeypatch.setattr(replay, "ROOT", tmp_path)
    (tmp_path / "games").mkdir()
    game = dict(id="0011", white=True, plies=2, pgn="test", site="private")
    moves = [["a2a3", 10, None]]
    source = replay.Recorded("fast", [game], {"frozen": True})
    assert source(game["id"]) is None
    path = tmp_path / "games/0011.json"
    row = dict(
        study=source.digest,
        game=study.public(game),
        targets=[dict(score=[340, -500])],
        modes={"fast": [dict(moves=moves, ms=5)], "classical": [dict(moves=[])]},
    )
    path.write_text(json.dumps(row))
    assert json.loads(source(game["id"])) == {
        "engine": "sf16-nnue-5af11540bbfe/d11/schema3",
        "candidates": [moves],
    }
    path.write_text(json.dumps(row | {"study": "different"}))
    with pytest.raises(ValueError):
        source(game["id"])


def test_worker_rechecks_middle_move_for_each_color():
    record = {"verified": [1, 3], "candidates": [[1], [1], [1, 2, 3], [1], []]}
    assert score.check_worker({"white": True, "plies": 4}, record, True) == 4
    with pytest.raises(ValueError):
        score.check_worker({"white": False, "plies": 4}, record, True)


def test_conditional_probabilities_and_excluded_move_hits():
    act = dict(site="1", ply=2, moves=[["a", 100], ["b", 80]], played="c")
    label = dict(i=2, played="c", score=[340, 5])
    pred = dict(moves=[dict(uci="b", probability=0.7), dict(uci="a", probability=0.3)], risk=0.2)
    r = score.decision(pred, act, label)
    assert r["mistake"] and not r["hit"] and not r["three"] and not r["covered"]
    assert r["first"] == "b" and r["prob"] == 0
    with pytest.raises(ValueError):
        score.decision(pred | dict(moves=pred["moves"][::-1]), act, label)
    with pytest.raises(ValueError):
        score.decision(pred, act, label | dict(i=4))
    with pytest.raises(ValueError):
        score.decision(pred | dict(risk=1.2), act, label)


def test_opposing_weighted_results_and_unchanged_opponent_grades():
    a = pl.DataFrame(
        dict(
            site=["short", "long", "long", "long"],
            n=[1, 3, 3, 3],
            y=[1.0] * 4,
            v6=[0.5] * 4,
            own=[True, False, True, False],
            cost=[0.2, 0.3, 0.1, 0.4],
            top=["a"] * 4,
            grade=["mistake", "blunder", "inaccuracy", "blunder"],
            narrow=[True, False, False, False],
        )
    )
    b = a.with_columns(
        pl.Series("v6", [0.95, 0.38, 0.38, 0.38]),
        pl.Series("cost", [0.1, 0.0, 0.10001, 0.4]),
        pl.Series("narrow", [False, False, True, False]),
        pl.Series("top", ["b", "b", "a", "b"]),
    )
    paired = score.contrast(a, b)
    assert paired["per_game"]["delta"] < 0 < paired["per_turn"]["delta"]
    changed = score.grade_changes(a, b)
    assert changed["mistake_boundary_changed"] == 2
    assert changed["top_changed"] == changed["lost"] == changed["gained"] == 1
    assert changed["cost_over_5pp"] == 1


def test_classical_followup_uses_v61_and_only_disagreements_for_each_reference():
    f = pl.DataFrame(
        dict(
            site=["a", "a", "b", "b"],
            n=[2] * 4,
            y=[1.0, 0.0, 0.0, 1.0],
            cp=[0] * 4,
            v2=[0.5] * 4,
            v4=[0.5] * 4,
            v6=[0.5] * 4,
            played=[0.9, 0.5, 0.1, 0.5],
            own=[True, False, True, False],
            tagged=[False] * 4,
            stm=[20] * 4,
        )
    )
    followup = score.classical_followup(f)
    assert followup["games"] == 2 and followup["turns"] == 4
    assert followup["per_game"]["v2"]["delta"] < 0
    assert set(followup["disagreement"]) == {"lichess", "stockfish_wdl"}
    for check in followup["disagreement"].values():
        assert check["n_region"] == 2
        assert check["pass"]
