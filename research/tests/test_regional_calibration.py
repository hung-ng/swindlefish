"""Tests for the per-region calibration report.

The report exists because aggregate calibration hides subpopulation failure: mate
rows predict ~0.13 and land in a decile dominated by well-calibrated non-mate rows
near -1000cp, so a 4pp error averages away. These tests pin the arithmetic and the
region definitions, using synthetic frames with known answers.
"""

from __future__ import annotations

import numpy as np
import polars as pl

from scripts.regional_calibration import RegionStat, regional_report, regions


def _frame(rows: list[dict]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "eval_cp": pl.Int32,
            "is_mate": pl.Boolean,
            "stm_clock": pl.Float64,
            "result": pl.Float64,
        },
    )


class TestRegions:
    def test_mate_low_clock_region_selects_only_mate_rows(self):
        frame = _frame(
            [
                {"eval_cp": -10000, "is_mate": True, "stm_clock": 45.0, "result": 0.0},
                {"eval_cp": -900, "is_mate": False, "stm_clock": 45.0, "result": 0.0},
            ]
        )
        mask = regions(frame)["mate_clock_30_60"]
        assert mask.to_list() == [True, False]

    def test_winning_scramble_region_needs_both_eval_and_clock(self):
        frame = _frame(
            [
                {"eval_cp": 400, "is_mate": False, "stm_clock": 5.0, "result": 1.0},
                {"eval_cp": 400, "is_mate": False, "stm_clock": 50.0, "result": 1.0},
                {"eval_cp": 50, "is_mate": False, "stm_clock": 5.0, "result": 1.0},
            ]
        )
        mask = regions(frame)["winning_scramble"]
        assert mask.to_list() == [True, False, False]

    def test_saturated_non_mate_excludes_mate(self):
        frame = _frame(
            [
                {"eval_cp": -10000, "is_mate": True, "stm_clock": 60.0, "result": 0.0},
                {"eval_cp": -1500, "is_mate": False, "stm_clock": 60.0, "result": 0.0},
            ]
        )
        mask = regions(frame)["saturated_non_mate"]
        assert mask.to_list() == [False, True]


class TestRegionalReport:
    def test_residual_is_predicted_minus_actual_in_points(self):
        frame = _frame(
            [
                {"eval_cp": 400, "is_mate": False, "stm_clock": 5.0, "result": 0.0},
                {"eval_cp": 400, "is_mate": False, "stm_clock": 5.0, "result": 1.0},
            ]
        )
        # Predicts 0.80 mean; actual is 0.50. Residual = +30pp.
        stats = regional_report(frame, np.array([0.8, 0.8]))
        winning = next(s for s in stats if s.name == "winning_scramble")
        assert winning.n == 2
        assert winning.mean_predicted == 0.8
        assert winning.mean_actual == 0.5
        assert abs(winning.residual_pp - 30.0) < 1e-9

    def test_empty_region_is_omitted_not_reported_as_zero(self):
        frame = _frame(
            [{"eval_cp": 10, "is_mate": False, "stm_clock": 600.0, "result": 0.5}]
        )
        names = {s.name for s in regional_report(frame, np.array([0.5]))}
        assert "winning_scramble" not in names

    def test_returns_region_stat_instances(self):
        frame = _frame(
            [{"eval_cp": 400, "is_mate": False, "stm_clock": 5.0, "result": 1.0}]
        )
        stats = regional_report(frame, np.array([0.7]))
        assert all(isinstance(s, RegionStat) for s in stats)
