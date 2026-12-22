"""Pure-logic tests for the expensive validation command-line tools."""

from __future__ import annotations

from argparse import Namespace

import polars as pl
import pytest

from scripts.candidate_coverage import coverage_at_width
from scripts.move_selection.scoring_study import load_escapes, load_sample, load_timed_moves
from swindlefish.validation import auc, limit_per_group, select


def test_coverage_at_width_handles_missing_moves():
    assert coverage_at_width([1, 4, None, 9], 5) == pytest.approx(0.5)
    assert coverage_at_width([], 5) == 0.0


class TestAuc:
    def test_perfect_separation(self):
        assert auc([0.8, 0.9], [0.1, 0.2]) == 1.0

    def test_reverse_separation(self):
        assert auc([0.1], [0.9]) == 0.0

    def test_ties_get_half_credit(self):
        assert auc([0.5], [0.5]) == 0.5

    def test_missing_class_is_neutral(self):
        assert auc([], [0.5]) == 0.5


def _frame():
    return pl.DataFrame(
        {
            "group": ["escape", "escape", "control", "control"],
            "pressure": [0.8, 0.05, 0.7, 0.02],
            "stm_clock": [180.0, 5.0, 200.0, 2.0],
        }
    )


def test_primary_and_secondary_select_different_clock_regimes():
    assert select(_frame(), "primary").height == 2
    assert select(_frame(), "secondary").height == 2


def test_limit_is_applied_per_group_not_to_storage_order():
    limited = limit_per_group(_frame(), 1)
    assert limited.height == 2
    assert set(limited["group"].to_list()) == {"escape", "control"}


def test_trap_support_and_ranking_draw_different_samples(tmp_path):
    path = tmp_path / "positions.parquet"
    _frame().reverse().write_parquet(path)
    args = Namespace(data=str(path), limit=1, regime="primary")
    assert load_escapes(args)["stm_clock"].to_list() == [5.0]
    assert load_sample(args)["stm_clock"].to_list() == [180.0, 200.0]


def test_temperature_fit_limits_only_moves_with_a_clock(tmp_path):
    path = tmp_path / "moves.parquet"
    pl.DataFrame({"base_seconds": [0, 180, 300]}).write_parquet(path)
    assert load_timed_moves(str(path), 1)["base_seconds"].to_list() == [180]
    assert load_timed_moves(str(path), 0)["base_seconds"].to_list() == [180, 300]
