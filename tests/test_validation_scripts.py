"""Pure-logic tests for the expensive validation command-line tools."""

from __future__ import annotations

import sys
from pathlib import Path

import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from candidate_coverage import coverage_at_width  # noqa: E402
from validate_scoring import auc, limit_per_group, select  # noqa: E402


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
