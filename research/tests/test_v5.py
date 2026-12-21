"""Regression tests for the v5 experiment. No archives or engines required."""

from __future__ import annotations

import io
import json
import sys
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import chess
import numpy as np
import polars as pl
import pytest

from swindlefish.data.games import extract_game
from swindlefish.winprob.history import FEATURE_NAMES
from swindlefish.winprob.v5 import CLOCK, FEATURES, GEOMETRY, forecasts, geometry

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import december_v5
import human_v5
from depth_v5 import paired
from lookahead_probe import maia_policy
from player_v5 import history, shuffle_profiles
from sample_v5 import collect, score
from v5_rows import clock_rows, decision_rows, flag_turn
from validate_v5 import compare

PGN = """[Event "Rated Blitz game"]
[Site "https://lichess.org/fixture1"]
[Result "0-1"]
[WhiteElo "1810"]
[BlackElo "1795"]
[TimeControl "180+2"]
[Termination "Time forfeit"]

1. e4 { [%eval 0.2] [%clk 0:03:00] } 1... e5 { [%eval 0.25] [%clk 0:02:58] }
2. Nf3 { [%eval 0.2] [%clk 0:00:01] } 2... Nc6 { [%eval 0.3] [%clk 0:02:50] } 0-1
"""


def game():
    return asdict(extract_game(PGN))


def test_includes_unplayed_turn_only_for_side_that_flagged():
    g = game()
    turns = list(clock_rows(g))
    assert [t[:2] for t in turns] == [(180, 180), (180, 178), (178, 1), (1, 170)]
    assert [t[-1] for t in turns] == [0, 0, 0, 1]
    played = decision_rows(g)
    assert [p["flagged"] for p in played] == [False, False, False, True]
    last = played[-1]
    assert (last["ply"], last["stm_clock"], last["ev_cp"], last["result"]) == (4, 1, 30, 0)
    assert not last["played"] and last["weight"] == 1
    assert last["stm_legal_moves"] == chess.Board(last["fen"]).legal_moves.count()
    assert flag_turn({**g, "white_score": 0.5})
    assert not flag_turn({**g, "white_score": 1})
    assert len(decision_rows({**g, "termination": "Normal"})) == 3


def test_suffix_changes_no_feature():
    g = game()
    other = game()
    other["moves"][2:] = ["f1c4", "f8c5"]
    other["clock"][2:] = [170, 155]
    other["eval_cp"][2:] = [-901, 123]
    other["white_score"] = 1
    a, b = decision_rows(g)[1], decision_rows(other)[1]
    assert a["played"] != b["played"]
    for k in (*FEATURE_NAMES, *GEOMETRY):
        np.testing.assert_equal(a[k], b[k], err_msg=k)
    assert set((*CLOCK, *FEATURES)).isdisjoint(
        {"result", "tagged", "flagged", "reply", "played", "weight", "site", "gap"}
    )


def test_loose_piece_and_mirrored_geometry():
    board = chess.Board("7k/8/8/4p3/3Q4/8/8/K7 w - - 0 1")
    assert geometry(board)[:4] == [9, 9, 1, 9]
    assert geometry(board) == geometry(board.mirror())


def test_frozen_forecasts_respect_draws_after_flags():
    tree = {
        "features": ["ply"],
        "baseline": 0.0,
        "trees": [],
        "thresholds": [[]],
        "format": "swindlefish-trees-2",
    }
    bundle = {"score": tree, "draw": tree, "flag": tree, "lichess": [1, 1, 0, 0, 0, 0]}
    rows = pl.DataFrame(
        {
            "ply": [4] * 3,
            "gap": [0] * 3,
            "base_seconds": [60] * 3,
            "is_mate": [False] * 3,
            "can_win": [True, True, False],
            "can_lose": [True, False, False],
        }
    )
    p, draw, flags, live = forecasts(bundle, rows)
    np.testing.assert_allclose(p, 0.5)
    np.testing.assert_allclose(draw, [0.5, 1, 1])
    np.testing.assert_allclose(flags, 0.5)
    np.testing.assert_allclose(live, [0.25, 0.5, 0.5])


def test_analysis_uses_clean_fen_for_each_position_and_side():
    calls = []

    def analyse(board, limit, *, game, multipv, info):
        assert not board.move_stack
        calls.append((game, multipv))
        return [{"score": chess.engine.PovScore(chess.engine.Cp(23), board.turn)}]

    item = score(game(), SimpleNamespace(analyse=analyse), 8, "black")
    assert item["eval_cp"] == [-23, 23, -23, 23]
    assert len({id(c[0]) for c in calls}) == 4
    assert [c[1] for c in calls] == [20, 1, 20, 1]


def test_mixed_samples_fail_before_downloading(tmp_path):
    (tmp_path / "2026-04.sample.json").write_text("{}")
    with pytest.raises(ValueError, match="separate source"):
        collect("2026-04", 42, 0.413, tmp_path)


def test_maia_search_resets_before_reading_policy():
    board = chess.Board()
    log = []
    engine = SimpleNamespace(
        send=log.append,
        ready=lambda: log.append("ready"),
        read_until=lambda _: [
            f"info string {m.uci()} ( 2 ) N: 1 (P: 5.0%)" for m in board.legal_moves
        ],
    )
    policy, mass = maia_policy(SimpleNamespace(engine=lambda _: engine), board.fen(), 1500)
    assert log == ["ucinewgame", "ready", f"position fen {board.fen()}", "go nodes 1"]
    assert len(policy) == 20 and mass == pytest.approx(1.0)


def test_lure_is_chosen_before_observing_player_choice(monkeypatch):
    board = chess.Board()

    def scores(_engine, b, _depth):
        return {m: -600 if m.uci() == "e2e4" else 0 for m in b.legal_moves}

    monkeypatch.setattr(human_v5, "lines", scores)
    policy = {m: 0.24 if m.uci() == "e2e4" else 0.04 for m in board.legal_moves}
    pool = SimpleNamespace(policy=lambda *_: policy)
    row = {
        "site": "x",
        "ply_index": 0,
        "fen": board.fen(),
        "stm_rating": 1550,
        "played": "e2e4",
        "reply": "c7c5",
    }
    trap = human_v5.measure(None, pool, row, 7, False)
    safe = human_v5.measure(None, pool, {**row, "played": "d2d4"}, 7, False)
    assert trap["bait"] and trap["taken"] and trap["punished"]
    assert safe["bait"] and not safe["taken"] and safe["punished"] is None
    assert safe["mass"] == trap["mass"] == pytest.approx(0.76)


def test_earlier_ratings_exclude_simultaneous_and_later_games(tmp_path):
    path = tmp_path / "archives"
    rows = [
        ["a", 1, "bullet", 1450],
        ["b", 1, "blitz", 1400],
        ["c", 5, "blitz", 1500],
        ["d", 5, "blitz", 1550],
        ["e", 10, "blitz", 1800],
    ]
    path.write_text(json.dumps({"key": "abc 2026-04", "rows": rows}))
    rating, n, trend = history(path, {"d"})["d"][0][1]
    assert rating == 1400 and n == pytest.approx(np.log(2)) and trend == 0


def test_shuffle_keeps_both_colours_and_skill_band_together():
    f = pl.DataFrame(
        {
            "site": ["a", "b", "c", "a", "b", "c"],
            "level": [1500, 1500, 500] * 2,
            "ply": [2, 3, 2, 3, 4, 3],
        }
    )
    x = np.array([[1, -2, 3, -1, 2, -3]]).T
    shuffled = shuffle_profiles(f, x)
    np.testing.assert_equal(shuffled[:3], -shuffled[3:])
    assert shuffled[2, 0] == 3


def test_uncertainty_clusters_repeated_positions():
    rows = pl.DataFrame({"site": ["a", "b"]})
    ys = [np.array([1, 0]), np.array([0.5, 0.5]), np.array([0.8, 0.6])]
    simple = compare(rows, *ys)
    twice = compare(pl.concat([rows, rows]), *[np.tile(x, 2) for x in ys])
    assert simple["games"] == twice["games"] == 2
    assert simple["ci"] == pytest.approx(twice["ci"])


def test_monthly_replay_refuses_changed_model(tmp_path):
    path = tmp_path / "model"
    path.write_text("new weights")
    with pytest.raises(ValueError, match="frozen candidate"):
        december_v5.verify({"files": {str(path): "original"}})


def test_unpublished_archive_stops_before_collection(tmp_path, monkeypatch):
    lock = tmp_path / "lock"
    lock.write_text('{"files":{}}')
    monkeypatch.setattr(december_v5, "LOCK", lock)
    monkeypatch.setattr(december_v5, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["december_v5.py", "december"])
    monkeypatch.setattr(
        december_v5.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"2026-11\n")
    )
    monkeypatch.setattr(december_v5, "run", lambda *_: pytest.fail("started collection"))
    with pytest.raises(SystemExit, match="not been published"):
        december_v5.main()


def test_matched_depth_requires_same_state_and_result():
    f = pl.DataFrame({"site": ["a", "b"], "ply_index": [1, 4], "fen": ["x", "y"], "result": [0, 1]})
    assert paired(f, f.reverse()).equals(f)
    with pytest.raises(ValueError, match="Pair mismatch"):
        paired(f, f.with_columns(pl.lit("x").alias("fen")))
    with pytest.raises(ValueError, match="Pair mismatch"):
        paired(f, f.with_columns((1 - pl.col("result")).alias("result")))
