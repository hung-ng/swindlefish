from __future__ import annotations

import numpy as np

from scripts.measure_mating_material_bounds import (
    apply_mating_material_bounds,
    build_report,
    score_bounds,
)


def test_score_bounds_cover_the_four_material_cases():
    assert score_bounds("6qk/8/8/8/8/8/8/KQ6 w - - 0 1") == (0.0, 1.0)
    assert score_bounds("7k/8/8/8/8/8/8/KQ6 w - - 0 1") == (0.5, 1.0)
    assert score_bounds("7k/8/8/8/8/8/8/KQ6 b - - 0 1") == (0.0, 0.5)
    assert score_bounds("7k/8/8/8/8/8/8/K7 w - - 0 1") == (0.5, 0.5)


def test_two_knights_can_mate_under_the_reference_predicate():
    assert score_bounds("7k/8/8/8/8/8/8/KNN5 w - - 0 1") == (0.5, 1.0)


def test_apply_bounds_clamps_each_row_independently():
    fens = [
        "7k/8/8/8/8/8/8/KQ6 w - - 0 1",
        "7k/8/8/8/8/8/8/KQ6 b - - 0 1",
        "6qk/8/8/8/8/8/8/KQ6 w - - 0 1",
    ]
    predictions = np.array([0.2, 0.8, 0.2])

    bounded = apply_mating_material_bounds(fens, predictions)

    assert np.array_equal(bounded, np.array([0.5, 0.5, 0.2]))


def test_report_records_firing_count_and_strict_delta_gate():
    target = np.array([1.0, 0.0, 0.5])
    unbounded = np.array([0.2, 0.8, 0.5])
    bounded = np.array([0.5, 0.5, 0.5])

    report = build_report(target, unbounded, bounded)

    assert report["n"] == 3
    assert report["bound_firing_count"] == 2
    assert report["bounded_minus_unbounded"] < 0
    assert report["passed"] is False
