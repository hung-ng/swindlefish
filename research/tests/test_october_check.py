"""Offline checks of the archive filter and game weighting."""

import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from october_check import full_clocks, measure


def test_both_opening_readings_must_match_the_declared_base():
    game = dict(base_seconds=180, starts=(180, 180), clock=[180, 180, 87])
    assert full_clocks(game)
    assert not full_clocks(game | dict(clock=[90, 180]))
    assert not full_clocks(game | dict(clock=[180, 90]))
    assert not full_clocks(game | dict(starts=(90, 180)))
    assert not full_clocks(dict(base_seconds=0, starts=(0, 0), clock=[0, 0]))


def test_calibration_gives_each_game_one_vote_in_the_selected_band():
    scores = measure(np.array([0, 0, 1]), np.array([0, 0, 1]), np.array([0.2, 0.3, 0.25]))
    assert scores["turns"] == 3 and scores["games"] == 2
    assert scores["observed"] == 0.5
    assert scores["predicted"] == 0.25
    assert scores["bias"][0] == -0.25
    assert scores["brier"] == pytest.approx((0.2**2 + 0.3**2) / 4 + 0.75**2 / 2)
