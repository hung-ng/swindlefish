"""Offline regressions for mover perspective, sample selection and diagnostics."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from failure_v61 import _standardized, diagnose, estimate, examples, missed_mates, rating_effect


def frame():
    return pl.DataFrame(
        {
            "site": ["hidden1", "hidden1", "hidden2", "hidden3", "hidden4", "hidden4"],
            "tagged": [True, True, True, True, False, False],
            "level": 1600,
            "gap": [400, -400, 360, 250, -260, -260],
            "result": [0.0, 1.0, 1.0, 0.0, 0.5, 0.5],
            "ply": [1, 2, 10, 40, 61, 62],
            "ev_cp": [400, -400, 300, -20, -1000, 0],
            "stm_clock": [10, 80, 80, 15, 12, 0],
            "opp_clock": [85, 10, 9, 11, 16, 15],
            "base_seconds": 180,
            "increment": 0,
            "flagged": [False] * 5 + [True],
            "timeout": [False] * 4 + [True, True],
        }
    )


def test_contributions_add_and_only_played_decisions_count():
    f = frame()
    data = diagnose(f, [0.5] * 6, [0.91, 0.09, 0.92, 0.7, 0.04, 0.07])
    assert data["all"]["overall"]["rows"] == 5
    assert "hidden" not in json.dumps(data, allow_nan=False)
    tagged = data["tagged"]
    assert tagged["wide"]["games"] == 2
    assert tagged["wide_upset"]["rows"] == 2
    assert tagged["wide"]["favorite_score"]["observed"] == pytest.approx(1 / 3)
    assert tagged["wide"]["favorite_score"]["candidate"] == pytest.approx((0.91 + 0.91 + 0.92) / 3)
    loss = sum(tagged[k]["contribution"] for k in ("wide_upset", "wide_favorite_won", "within_250"))
    assert loss == pytest.approx(tagged["overall"]["delta"]["mean"])
    assert data["untagged"]["wide_draw"]["rows"] == 1


def test_clock_and_advantage_belong_to_the_predicted_leader():
    data = diagnose(frame(), [0.5] * 6, [0.91, 0.09, 0.92, 0.7, 0.04, 0.07])["tail"]
    low = data["low_clock"]
    assert low["rows"] == 2
    assert low["games"] == 1
    assert low["actual"] == 0
    assert low["lost_with_rating_edge"] == low["lost_with_300cp_edge"] == 2
    assert low["overprediction"]["ci"] is None
    assert data["more_time"]["rows"] == 2
    assert data["more_time"]["actual"] == 0.75
    assert data["more_time"]["lost_games"] == 0


def test_invalid_input_is_rejected():
    for p in ([0.2] * 5, [1.01] * 6, [float("nan")] * 6):
        with pytest.raises(ValueError):
            diagnose(frame(), [0.5] * 6, p)
    with pytest.raises(ValueError):
        diagnose(frame().with_columns(pl.lit(2).alias("result")), [0.5] * 6, [0.5] * 6)


def test_rating_effect_uses_higher_rated_side_for_both_colors():
    result = rating_effect(
        np.array([400, -400, 251, 250]), np.array([0.4, 0.6, 0.8, 0.7]), np.full(4, 0.5)
    )
    assert result["wide"]["reversed"] == result["wide"]["below_minus_5pp"] == 2
    assert result["wide"]["rows"] == 3
    assert result["wide"]["mean"] == pytest.approx(0.1 / 3)
    assert result["medium"]["mean"] == pytest.approx(0.2)


def test_interval_clusters_games_instead_of_adjacent_plies():
    group = np.array([0, 0, 1, 1])
    values = np.array([1.0, 1.0, 0.0, 0.0])
    assert estimate(group, values) == estimate(group[::2], values[::2])


def test_standardization_keeps_only_comparable_cells_and_weights_by_size():
    tags = np.array([True, False, True, False, False, True, True])
    upset = np.array([True, False, True, True, True, False, True])
    strata = np.array([[0], [0], [1], [1], [1], [1], [2]])
    stats = _standardized(tags, upset, strata)
    assert stats["cells"] == 2 and stats["covered"] == 6
    assert stats["tag_rate_upset"] == pytest.approx((2 + 4 / 3) / 6)
    assert stats["tag_rate_favorite_win"] == pytest.approx(4 / 6)
    with pytest.raises(ValueError):
        _standardized(tags, upset, np.arange(7)[:, None])


def test_mate_opportunity_and_legal_reply_are_separate_from_the_result():
    fen = "r4rk1/pp3p1p/3p1Q1B/4p1P1/1q2P3/Pn1PKP1P/4B3/6R1 w - - 0 22"
    f = (
        frame()
        .head(2)
        .with_columns(
            pl.lit(fen).alias("fen"),
            pl.lit(1.0).alias("mate_moves"),
            pl.lit(1.0).alias("mate_sign"),
            pl.Series("played", ["g1g2", "f6g7"]),
        )
    )
    p4 = np.array([0.8, 0.95])
    p6 = np.array([0.97, 0.99])
    row = examples(f, p4, p6)[0]
    assert row["mates"] == ["Qg7#"]
    assert row["played"] == "Rg2" and row["mate_replies"] == ["Qd4#"]
    assert "site" not in row and "fen" not in row
    m = missed_mates(f, p4, p6)
    assert m["low_clock"]["played_mate"] == 0
    assert m["more_time"]["played_mate"] == 1
