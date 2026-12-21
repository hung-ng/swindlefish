"""Guard clock labels, the held-out slice and the browser's exported model."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import clock_v62 as study

from swindlefish.winprob.clock_v62 import baseline, boundary, clock_risk

CASES = json.loads(study.MODEL.with_name("goldensClockV62.json").read_text())


def rows(game):
    selected = list(range(1, len(game["moves"])))
    raw = study.replay(game, study.NoSearch(), 6, 2, selected=selected)
    return study.enrich(pl.DataFrame(raw, infer_schema_length=None))


def test_slice_counts_valid_games_only(monkeypatch):
    monkeypatch.setattr(study, "parse", lambda i: None if i % 5 == 0 else i)
    raw = list(range(6500))
    valid = [i for i in raw if i % 5]
    slices = {}
    for name, (_, start, end) in study.HOLDOUT.items():
        slices[name] = list(study.valid_games(raw, start, end))
    assert slices["extra"] == valid[1250:4250]
    assert slices["deep"] == valid[1250:1500]
    assert slices["deep"] + slices["extension"] == slices["extra"]


def test_movers_clock_and_actual_forfeit():
    g = study.parse(CASES[0]["pgn"])
    assert study.low_plies(g) == [6, 7, 8, 9, 10]
    assert study.low_plies({**g, "termination": "Normal"}) == [6, 7, 8, 9]
    assert study.low_plies({**g, "white_score": 1}) == [6, 7, 8, 9]
    assert study.low_plies({**g, "white_score": 0.5})[-1] == 10
    shortened = {**g, "moves": g["moves"][:-1], "clock": g["clock"][:-1]}
    assert study.low_plies(shortened) == [6, 7, 8]
    assert study.low_plies({**shortened, "white_score": 1}) == [6, 7, 8, 9]
    f = rows(g)
    assert f["stm_clock"].to_list() == [15, 15, 15, 3, 4, 2, 2, 1, 2, 0]
    assert f["flagged"].to_list() == [False] * 9 + [True]
    assert f["in_check"][-1] == 1


def test_no_future_clocks_results_or_engine_inputs():
    g = study.parse(CASES[0]["pgn"])
    original = rows(g)
    alternate = rows(
        {
            **g,
            "white_score": 1,
            "termination": "Normal",
            "clock": g["clock"][:6] + [0] * 4,
            "moves": g["moves"][:6] + ["Nxc3", "Nc6", "Nf3", "Nf6"],
        }
    )
    assert original.head(6).select(study.ALL).equals(alternate.head(6).select(study.ALL))
    model = json.loads(study.MODEL.read_text())
    assert set(model["tree"]["features"]) <= set(study.ALL)
    assert not any(k.startswith("ev_") or k.startswith("mate") for k in study.ALL)


def test_boundary_counterfactuals_and_fallback():
    old = json.loads(study.OLD.read_text())
    model = json.loads(study.MODEL.read_text())
    source = rows(study.parse(CASES[0]["pgn"])).tail(1)
    times = [-1.0, 0.0, 0.5, 1.0, 1.5, 2.0, 2.99, 3.0, 4.0, 50.0, np.nan]
    f = pl.concat([source.with_columns(pl.lit(t).alias("stm_clock")) for t in times])
    previous = baseline(old, f)
    risk = clock_risk(old, model, f)
    assert previous[1] == previous[3]
    assert risk[1] > risk[3]
    assert np.all(np.diff(risk[1:-1]) <= 1e-12)
    assert np.all(risk[1:7] >= boundary(old, f)[1:7])
    assert np.array_equal(risk[[0, 7, 8, 9, 10]], previous[[0, 7, 8, 9, 10]])
    assert np.array_equal(clock_risk(old, None, f), previous)


def test_exports_and_frozen_evidence_match():
    report = json.loads(Path("docs/v62-clock.json").read_text())
    assert report["selection"]["sha256"] == study.sha(study.MODEL)
    assert report["selection"]["v61_sha256"] == study.sha(study.OLD)
    assert report["paired"]["6"]["risk"] == report["paired"]["12"]["risk"]
    assert report["paired"]["12"]["sample"]["games"] == 2000
    assert report["november"]["risk"]["all"]["turns"] == report["depth12_live_score"]["turns"]
    for expected, actual in zip(CASES, study.golden_cases(), strict=True):
        assert actual["pgn"] == expected["pgn"]
        for a, b in zip(expected["checks"], actual["checks"], strict=True):
            assert a == pytest.approx(b, abs=1e-12)
