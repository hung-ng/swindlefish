"""Study invariants that need neither game archives nor engine binaries."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import chess
import numpy as np
import polars as pl
import pytest

from swindlefish.winprob.v6 import regularized

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import grading_calibration as cal
import grading_december as holdout
import grading_replay as replay
import grading_score as score
import grading_search as search

PGN = """[Event "Rated Blitz game"]
[Site "https://lichess.org/fixture1"]
[White "White"]
[Black "Black"]
[WhiteElo "1300"]
[BlackElo "1500"]
[Result "0-1"]
[TimeControl "180+0"]
[Termination "Normal"]

1. e4 { [%clk 0:02:57] } e5 { [%clk 0:02:54] } 0-1
"""


def job():
    game = dict(id="0001", pgn=PGN, plies=2, result=0.0, white=True, tagged=False, window=0)
    row = dict(ply=1, white=True, own=True, cp=12, stm=180, opp=180)
    other = dict(
        ply=2,
        white=False,
        own=False,
        cp=10,
        stm=180,
        opp=177,
        cost=0.0,
        stm_rating=1500,
        opp_rating=1300,
        in_check=0,
        stm_legal_moves=20,
    )
    review = dict(id="0001", rows=[row, other])
    opening = [[m.uci(), 12, None] for m in chess.Board().legal_moves]
    return game, review, [opening, [["e7e5", 10, None]], [["g1f3", 11, None]]]


def test_target_is_the_movers_score_and_first_and_unplayed_turns_are_excluded():
    game, review, lines = job()
    (row,) = list(score.rows(game, review, lines))
    assert row["ply"] == row["n"] == 1 and row["y"] == 1
    assert row["stm_clock"] == 180 and row["opp_clock"] == 177
    assert row["gap"] is None
    review["rows"][1]["stm"] = 174
    with pytest.raises(ValueError, match="misaligned"):
        list(score.rows(game, review, lines))


def test_berserk_clocks_survive_pgn_anonymization():
    from replay_v62 import strip_names

    game, review, lines = job()
    game["pgn"] = strip_names('[BlackBerserk "true"]\n' + PGN, 1)
    review["rows"][0]["opp"] = 90
    review["rows"][1]["stm"] = 90
    (row,) = list(score.rows(game, review, lines))
    assert row["stm_clock"] == 90


def test_python_history_uses_black_start_for_pace():
    from audit_v6 import FixedSearch, audit
    from rows_v6 import parse
    from rows_v6 import replay as build_rows

    text = ('[BlackBerserk "true"]\n' + PGN).replace("0:02:54", "0:01:26")
    text = text.replace(" } 0-1", " } 2. Nf3 { [%clk 0:02:55] } Nc6 { [%clk 0:01:24] } 0-1")
    assert audit(text) == (4, 3)
    rows = build_rows(parse(text), FixedSearch(), 6, 2)
    assert rows[0]["stm_clock"] == 90
    assert rows[1]["opp_last_spent"] == 4
    assert rows[2]["stm_mean_spent"] == 4


def test_reject_wrong_source_rating_or_search_width():
    game, review, lines = job()
    with pytest.raises(ValueError, match="candidate list"):
        list(score.rows(game, review, [lines[0][:-1], *lines[1:]]))
    review["rows"][1]["opp_rating"] = 999
    with pytest.raises(ValueError, match="differ"):
        list(score.rows(game, review, lines))


def test_resuming_a_search_requires_a_matching_sample_and_manifest(tmp_path, monkeypatch):
    game, _, lines = job()
    path = tmp_path / "0001.json"
    path.write_text(json.dumps(dict(game="stale", lines=lines)))
    monkeypatch.setattr(search, "ENGINE", path)
    with pytest.raises(ValueError, match="Unversioned"):
        search.run([game], tmp_path, 1)
    with pytest.raises(ValueError, match="Wrong search"):
        replay.records(game, tmp_path)
    (tmp_path / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="Wrong search manifest"):
        replay.validate([game], tmp_path, search.PLAN)


def test_calibration_is_monotone_and_obeys_material_bounds():
    p = np.linspace(0.01, 0.99, 99)
    f = pl.DataFrame(dict(can_win=p < 1, can_lose=p > 0))
    for kind, coefficients in [("temperature", [0, 1]), ("segments", [0, 1, 1, 1])]:
        np.testing.assert_allclose(cal.adjust(f, p, kind, coefficients), p)
    q = cal.adjust(f, p, "segments", [0, 1.2, 0.8, 1.3])
    assert np.all(np.diff(q) > 0)
    locked = f.with_columns(can_win=False, can_lose=False)
    assert np.all(cal.adjust(locked, p, "temperature", [0, 1]) == 0.5)


def test_equal_game_weights_and_regularization():
    f = pl.DataFrame(dict(site=["a", "b", "b", "b"]))
    w = cal.weights(f)
    np.testing.assert_allclose(w, [1, 1 / 3, 1 / 3, 1 / 3])
    x, y = np.ones((4, 1)), np.array([0.0, 1.0, 1.0, 1.0])
    assert regularized(x, y, [0], [(-1, 1)], weights=w) == pytest.approx([0])
    assert regularized(x, y, [0], [(-1, 1)])[0] > 0


def test_only_the_october_choice_can_advance_and_it_needs_both_checks():
    trials = {
        cal.BASE: dict(game_loss=0.5, worst_pp=3, interval=[0.0, 0.0]),
        "segments": dict(game_loss=0.49, worst_pp=2, interval=[-0.02, 0.0]),
        "context": dict(game_loss=0.47, worst_pp=4, interval=[-0.05, -0.01]),
    }
    assert cal.choose(trials) == "segments"
    assert score.promote(trials, "segments") == cal.BASE
    assert score.promote(trials, "context") == cal.BASE
    trials["segments"]["interval"][1] = -0.0001
    assert score.promote(trials, "segments") == "segments"
    assert score.promote(trials, cal.BASE) == cal.BASE


def test_eligibility_boundaries_and_empty_difficulty_rows():
    f = pl.DataFrame(
        dict(
            stm_rating=[1399, 1400, 1800, 1900],
            stm=[2, 3, 10, 60],
            ply=[19, 20, 59, 60],
            gap=[None, 0.049, 0.05, 0.15],
            in_check=[0, 1, 0, 0],
            stm_legal_moves=[1, 2, 2, 3],
            own=[False, True, True, True],
            tagged=[False] * 4,
        )
    )
    masks = score.bands(f)
    assert masks["rating_1400_1799"].sum() == 1
    assert masks["moves_11_30"].sum() == 2
    assert masks["seconds_under_3"].sum() == 1
    assert masks["gap_5_to_15pp"].sum() == 1
    assert masks["gap_15pp_plus"].sum() == 1
    assert masks["forced"].sum() == 1


def test_sf16_reference_uses_actual_ply_and_expected_score_for_draws():
    f = pl.DataFrame(dict(cp=[0, 100, -100, 100], ply=[64, 64, 64, 160]))
    p = score.sf16_reference(f)
    np.testing.assert_allclose(p[:3], [0.5, 0.75, 0.25])
    assert p[3] != p[1]


def test_release_check_fails_on_tie_miscalibration_or_missing_disagreements():
    references = {"lichess": {"pass": True}, "stockfish_wdl": {"pass": True}}
    result = dict(
        per_game={"v2": {"ci": [-0.02, -0.001]}},
        models={"played": {"worst_pp": 3}},
        disagreement=references,
    )
    assert all(holdout.checks(result).values())
    result["per_game"]["v2"]["ci"][1] = 0
    result["models"]["played"]["worst_pp"] = 3.01
    references["stockfish_wdl"]["pass"] = False
    assert holdout.checks(result) == dict(
        game_loss=False, calibration=False, lichess=True, stockfish_wdl=False
    )


def test_holdout_decision_can_be_saved_with_numpy_intervals(tmp_path):
    result = dict(
        per_game={"v2": {"ci": [np.float64(-0.02), np.float64(-0.001)]}},
        models={"played": {"worst_pp": np.float64(3.01)}},
        disagreement={"lichess": {"pass": True}, "stockfish_wdl": {"pass": True}},
    )
    gates = holdout.checks(result)
    path = tmp_path / "decision.json"
    score.save(path, dict(gates=gates, passed=all(gates.values()), scores=result))
    saved = json.loads(path.read_text())
    assert saved["gates"]["game_loss"] is True
    assert saved["gates"]["calibration"] is False
    assert saved["passed"] is False


def test_no_game_download_before_verification_or_publication(tmp_path, monkeypatch):
    monkeypatch.setattr(holdout, "FREEZE", tmp_path / "freeze.json")
    monkeypatch.setattr(holdout, "OUT", tmp_path / "result.json")
    monkeypatch.setattr(holdout, "lock", lambda: {"candidate": "original"})
    monkeypatch.setattr(holdout, "ROOT", tmp_path)
    monkeypatch.setattr(holdout, "open_windows", lambda *a, **kw: pytest.fail("Opened archive"))
    calls = []

    def index(url, timeout):
        calls.append(url)
        return io.BytesIO((holdout.ARCHIVE + ".part\n").encode())

    monkeypatch.setattr(holdout.urllib.request, "urlopen", index)
    holdout.FREEZE.write_text("{}")
    with pytest.raises(ValueError, match="Frozen"):
        holdout.december(1)
    assert calls == []
    holdout.FREEZE.write_text(json.dumps(holdout.lock()))
    with pytest.raises(SystemExit, match="unavailable"):
        holdout.december(1)
    assert calls == [holdout.INDEX]
    assert not (tmp_path / "windows").exists()
    holdout.OUT.write_text("{}")
    with pytest.raises(FileExistsError):
        holdout.december(1)
    with pytest.raises(ValueError, match="Refusing"):
        score.save(holdout.OUT, {"different": True})
    assert calls == [holdout.INDEX]
