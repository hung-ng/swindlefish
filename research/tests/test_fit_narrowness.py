from __future__ import annotations

import numpy as np
import polars as pl
import pytest

from scripts.fit_narrowness import (
    build_comparison,
    evaluate_gate,
    game_bootstrap_interval,
    validate_inputs,
)
from swindlefish.narrowness import SearchIdentity, file_sha256, write_search_manifest


def sample_frame() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "sample_row_id": [0, 1, 2, 3],
            "game_id": [1, 1, 2, 2],
            "eval_cp": [-200, 0, 200, 400],
            "is_mate": [0, 0, 0, 0],
            "stm_rating": [1200, 1200, 1800, 1800],
            "opp_rating": [1200, 1200, 1800, 1800],
            "stm_clock": [5.0, 10.0, 60.0, 120.0],
            "opp_clock": [5.0, 10.0, 60.0, 120.0],
            "ply": [10, 11, 20, 21],
            "base_seconds": [180, 180, 300, 300],
            "increment": [0, 0, 3, 3],
            "result": [0.0, 1.0, 0.5, 0.5],
            "is_pilot": [True, True, True, True],
        }
    )


def search_rows() -> dict[int, dict]:
    return {
        index: {
            "sample_row_id": index,
            "k": k,
            "candidate_count": 20,
            "error": None,
        }
        for index, k in enumerate([0, 1, 3, 20])
    }


def test_build_comparison_uses_identical_rows_and_split():
    comparison = build_comparison(sample_frame(), search_rows(), seed=0)
    assert comparison.train_mask.dtype == np.bool_
    assert comparison.candidate_features.shape[1] == comparison.control_features.shape[1] + 1
    assert np.array_equal(comparison.candidate_features[:, -1], np.log1p(comparison.k))


def test_build_comparison_rejects_missing_search_rows():
    searches = search_rows()
    del searches[2]
    with pytest.raises(ValueError, match="missing"):
        build_comparison(sample_frame(), searches, seed=0)


def test_build_comparison_rejects_search_errors():
    searches = search_rows()
    searches[2]["error"] = "RuntimeError: stopped"
    searches[2]["k"] = None
    with pytest.raises(ValueError, match="error"):
        build_comparison(sample_frame(), searches, seed=0)


def test_pilot_gate_thresholds_are_inclusive():
    result = evaluate_gate(
        scope="pilot",
        control_loss=0.575,
        candidate_loss=0.572,
        max_calibration_pp=3.0,
        max_region_regression_pp=1.0,
        shape_passed=True,
    )
    assert result["passed"] is True


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("candidate_loss", np.nextafter(0.572, 1.0)),
        ("max_calibration_pp", np.nextafter(3.0, 4.0)),
        ("max_region_regression_pp", np.nextafter(1.0, 2.0)),
    ],
)
def test_pilot_gate_fails_just_outside_each_numeric_boundary(field, value):
    kwargs = {
        "scope": "pilot",
        "control_loss": 0.575,
        "candidate_loss": 0.572,
        "max_calibration_pp": 3.0,
        "max_region_regression_pp": 1.0,
        "shape_passed": True,
    }
    kwargs[field] = value
    assert evaluate_gate(**kwargs)["passed"] is False


def test_full_gate_accepts_exact_05700():
    assert evaluate_gate(
        scope="full",
        control_loss=0.575,
        candidate_loss=0.5700,
        max_calibration_pp=3.0,
        max_region_regression_pp=1.0,
        shape_passed=True,
    )["passed"]


def test_full_gate_rejects_next_float_above_05700():
    assert not evaluate_gate(
        scope="full",
        control_loss=0.575,
        candidate_loss=np.nextafter(0.5700, 1.0),
        max_calibration_pp=3.0,
        max_region_regression_pp=1.0,
        shape_passed=True,
    )["passed"]


def test_shape_failure_always_fails():
    assert not evaluate_gate(
        scope="pilot",
        control_loss=0.575,
        candidate_loss=0.560,
        max_calibration_pp=0.0,
        max_region_regression_pp=0.0,
        shape_passed=False,
    )["passed"]


def test_game_bootstrap_is_deterministic_and_ordered():
    game_id = np.array([1, 1, 2, 2, 3, 3])
    loss_delta = np.array([-0.1, -0.1, 0.0, 0.0, 0.1, 0.1])
    first = game_bootstrap_interval(game_id, loss_delta, replicates=200, seed=0)
    second = game_bootstrap_interval(game_id, loss_delta, replicates=200, seed=0)
    assert first == second
    assert first[0] <= first[1]


def test_validate_inputs_accepts_a_matching_pilot_search(tmp_path):
    sample = tmp_path / "sample.parquet"
    manifest = tmp_path / "search.json"
    sample.write_bytes(b"sample")
    identity = SearchIdentity(input_sha256=file_sha256(sample), depth=12, multipv=20)
    write_search_manifest(manifest, identity)

    assert validate_inputs(sample, manifest, "pilot", tmp_path / "missing.json") == identity


def test_validate_inputs_rejects_a_manifest_for_another_sample(tmp_path):
    sample = tmp_path / "sample.parquet"
    manifest = tmp_path / "search.json"
    sample.write_bytes(b"sample")
    write_search_manifest(manifest, SearchIdentity(input_sha256="different", depth=12, multipv=20))

    with pytest.raises(ValueError, match="search identity"):
        validate_inputs(sample, manifest, "pilot", tmp_path / "missing.json")


def test_validate_inputs_requires_a_passing_pilot_before_full_fit(tmp_path):
    sample = tmp_path / "sample.parquet"
    manifest = tmp_path / "search.json"
    pilot_report = tmp_path / "pilot.json"
    sample.write_bytes(b"sample")
    identity = SearchIdentity(input_sha256=file_sha256(sample), depth=12, multipv=20)
    write_search_manifest(manifest, identity)
    pilot_report.write_text('{"pilot_passed": false}')

    with pytest.raises(ValueError, match="pilot gate did not pass"):
        validate_inputs(sample, manifest, "full", pilot_report)
