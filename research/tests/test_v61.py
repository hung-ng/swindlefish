"""Offline checks for sampling, calibration, frozen exports and paired forecasts."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import chess
import numpy as np
import polars as pl
import pytest

from swindlefish.winprob.v61 import BOUNDS, IDENTITY, bounded, correction, fit_correction

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import app_inputs_v61 as live
import combine_v61 as combination
import validate_v61 as validation
from fit_v61 import four, sha
from pairs_v61 import continuation
from rows_v6 import plies
from rows_v61 import block
from sample_v61 import collect


def test_four_is_a_matched_block_for_every_game_length():
    rows = []
    games = []
    for n in range(2, 150):
        site = f"game-{n}"
        selected = block(site, n)
        assert len(set(selected)) == min(n - 1, 4)
        assert set(selected) <= set(plies(site, n))
        games.append(dict(site=site, clock=[10] * n))
        rows.extend(dict(site=site, ply_index=i) for i in plies(site, n))
    g = pl.DataFrame(games)
    f = pl.DataFrame(rows)
    assert len(four(f, g)) == sum(min(n - 1, 4) for n in range(2, 150))
    with pytest.raises(ValueError, match="Incomplete"):
        four(f.slice(1), g)


@pytest.mark.parametrize("month", ["2026-09", "2026-10", "2026-12"])
def test_archive_guard(month):
    with pytest.raises(ValueError, match="Outside"):
        collect(month)


def example():
    return dict(
        fen=chess.STARTING_FEN,
        ply=0,
        stm_rating=1800,
        opp_rating=1650,
        base_seconds=180,
        increment=3,
        stm_clock=11,
        opp_clock=45,
    )


def test_reply_uses_only_the_assumed_move_and_clocks():
    row = example()
    first = continuation(row, "e2e4")
    assert first == continuation(row | dict(played="d2d4", result=1, after_clock=0.2), "e2e4")
    assert first["stm_clock"] == 45 and first["opp_clock"] == 14
    assert first["ply"] == 1 and first["stm_rating"] == 1650 and first["opp_rating"] == 1800
    b = chess.Board()
    for m in ("f3", "e5", "g4"):
        b.push_san(m)
    assert continuation(row | dict(fen=b.fen()), "d8h4") is None


def test_no_reply_and_controls_are_outcome_blind(monkeypatch):
    def fake(rows):
        return pl.DataFrame(
            {
                k: [i + 1.0 for i in range(len(rows))]
                for k in (
                    "cp",
                    "safe",
                    "second_drop",
                    "lines",
                    "compact",
                    "compact_drop",
                    "maia",
                    "maia_drop",
                    "grouped",
                    "grouped_drop",
                )
            }
        )

    monkeypatch.setattr(combination, "inputs", fake)
    a = example() | dict(site="a", reply=None)
    b = example() | dict(site="b", reply=continuation(a, "e2e4"))
    assert combination.build([a])["has_reply"].item() == 0
    with pytest.raises(ValueError, match="one decision"):
        combination.build([a, a])
    f = combination.build([a, b])
    assert f["reply_cp"].to_list() == [0.0, 1.0]
    z = np.array([-0.5, 0.5])
    x = combination.matrices(f, z)
    changed = combination.matrices(
        f.with_columns(result=0, played=pl.lit("h2h4"), target=1, tagged=True), z
    )
    for key in x:
        np.testing.assert_array_equal(x[key], changed[key])
        if key.endswith("_both"):
            np.testing.assert_array_equal(x[key][:, :-2], x[key.replace("_both", "_own")])
            np.testing.assert_array_equal(x[key][:, :-4], x["search"])


def test_calibration_slopes_and_tail_clock_direction():
    z = np.linspace(-6.0, 6.0, 401)
    t = np.linspace(-2.0, 20.0, len(z))
    f = pl.DataFrame(
        dict(stm_clock=t, opp_clock=t[::-1], ev_cp=100 * z, result=(z > 0).astype(float))
    )
    x = correction(f, z)
    np.testing.assert_allclose(x @ IDENTITY, z)
    weights = fit_correction(f, z)
    assert all(low <= a <= high for a, (low, high) in zip(weights, BOUNDS, strict=True))
    for w in (weights, [b[1] for b in BOUNDS]):
        assert (np.diff(x @ w) >= -1e-12).all()
        for fixed in (-5.0, -0.5, 0.0, 0.5, 5.0):
            test = correction(f.with_columns(ev_cp=0.0), np.full(len(f), fixed))
            assert (np.diff(test @ w) >= -1e-12).all()


def test_material_caps():
    f = pl.DataFrame(dict(can_lose=[False, False, True, True], can_win=[False, True, False, True]))
    p = bounded(f, np.array([100, -10, 10, -10]))
    assert list(p[:3]) == [0.5, 0.5, 0.5]
    assert 0 < p[3] < 0.5


def test_depth_comparisons_reject_changed_rows():
    a = pl.DataFrame(
        dict(
            site=["a", "b", "c"],
            ply_index=[1, 7, 9],
            fen=["x", "y", "z"],
            result=1.0,
            flagged=False,
            weight=1.0,
        )
    )
    b = a.slice(1)
    assert validation.matched(a, b).tolist() == [False, True, True]
    for changed in [
        b.reverse(),
        b.with_columns(weight=2.0),
        b.with_columns(flagged=True),
        b.with_columns(result=0.0),
    ]:
        with pytest.raises(ValueError, match="Mismatched"):
            validation.matched(a, changed)


def test_annotation_alignment_keeps_geometry_and_checks_the_mover(monkeypatch):
    monkeypatch.setattr(live, "align", lambda f: f)
    old = pl.DataFrame(
        dict(
            site=["a", "b"],
            ply_index=[1, 2],
            ev_cp=[30.0, -50.0],
            ev_lag1=[10.0, 20.0],
            result=[0.0, 1.0],
            stm_clock=[100.0, 50.0],
        )
    )
    info = old.reverse().with_columns(ev_cp=15.0, ev_lag1=-5.0, stm_clock=0.0)
    original, changed = live.replace_evals(old, info)
    assert original.equals(old)
    assert changed["site"].to_list() == ["a", "b"]
    assert changed["stm_clock"].to_list() == [100.0, 50.0]
    assert changed["ev_cp"].to_list() == [15.0, 15.0]
    assert changed["ev_lag1"].to_list() == [-5.0, -5.0]
    with pytest.raises(ValueError, match="Mismatched mover"):
        live.replace_evals(old, info.with_columns(result=1.0))


def test_mate_distance_requires_an_exact_search_match():
    class Fixed:
        def send(self, _):
            pass

        def read_until(self, token):
            assert token == "bestmove"
            return ["info depth 12 multipv 1 score mate -5 pv e2e4", "bestmove e2e4"]

    r = dict(fen=chess.STARTING_FEN, moves=[["e2e4", -10000]])
    assert live.mate_distance(Fixed(), r) == 5
    with pytest.raises(ValueError, match="lines differ"):
        live.mate_distance(Fixed(), r | dict(moves=[["e2e4", 10000]]))


def test_freeze_cannot_be_overwritten(tmp_path, monkeypatch):
    path = tmp_path / "frozen.json"
    monkeypatch.setattr(validation, "LOCK", path)
    monkeypatch.setattr(validation, "fingerprints", lambda: {"score": "selected"})
    validation.check_lock(True)
    monkeypatch.setattr(validation, "fingerprints", lambda: {"score": "changed"})
    with pytest.raises(ValueError, match="changed"):
        validation.check_lock(True)
    assert json.loads(path.read_text()) == {"score": "selected"}


def test_published_inputs_match_freeze():
    freeze = json.loads(validation.LOCK.read_text())
    assert freeze["test"] == "2026-11"
    assert set(freeze["train"]).isdisjoint({"2026-09", "2026-10", "2026-11", "2026-12"})
    for path, digest in freeze["files"].items():
        if not path.startswith("data/"):
            assert sha(Path(path)) == digest
