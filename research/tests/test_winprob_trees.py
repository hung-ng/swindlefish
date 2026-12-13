"""The exported tree arrays reproduce sklearn's own predictions exactly."""

from __future__ import annotations

import json

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from swindlefish.winprob.trees import (
    FORMAT,
    INF_THRESHOLD,
    export_model,
    guard_mate,
    predict_logit,
)


def _model_and_data(seed: int = 0):
    rng = np.random.default_rng(seed)
    x = rng.normal(size=(4000, 4))
    # Missing values in training teach sklearn missing directions and NaN-only splits.
    x[rng.random(x.shape) < 0.15] = np.nan
    logit = np.nan_to_num(x[:, 0]) * 1.5 - np.nan_to_num(x[:, 1]) + np.isnan(x[:, 2]) * 0.8
    y = (rng.random(4000) < 1 / (1 + np.exp(-logit))).astype(int)
    model = HistGradientBoostingClassifier(
        max_iter=40, max_leaf_nodes=15, monotonic_cst=[1, 0, 0, 0], random_state=0
    ).fit(x, y)
    return model, x


def test_export_matches_sklearn_exactly():
    model, x = _model_and_data()
    exported = export_model(model, ("a", "b", "c", "d"))
    assert exported["format"] == FORMAT
    np.testing.assert_array_equal(predict_logit(exported, x), model.decision_function(x))


def test_export_is_valid_json_and_survives_a_round_trip():
    model, x = _model_and_data(1)
    exported = export_model(model, ("a", "b", "c", "d"))
    text = json.dumps(exported, allow_nan=False)
    np.testing.assert_array_equal(predict_logit(json.loads(text), x), model.decision_function(x))


def test_rounding_changes_logits_only_slightly():
    model, x = _model_and_data(2)
    exported = export_model(model, ("a", "b", "c", "d"), digits=9)
    assert np.abs(predict_logit(exported, x) - model.decision_function(x)).max() < 1e-6


def test_infinite_thresholds_become_the_sentinel():
    model, _ = _model_and_data()
    exported = export_model(model, ("a", "b", "c", "d"))
    for table in exported["thresholds"]:
        assert all(np.isfinite(v) for v in table)
        assert all(v <= INF_THRESHOLD for v in table)


def test_guard_mate_orders_mates_against_the_clamped_eval():
    score = np.array([0.6, 0.95, 0.4, 0.05, 0.5])
    level = np.array([0.9, 0.9, 0.1, 0.1, 0.9])
    sign = np.array([1.0, 1.0, -1.0, -1.0, 0.0])
    # Mating: raised to the level when below it. Being mated: lowered to it when
    # above. Non-mates pass through.
    assert guard_mate(score, level, sign).tolist() == [0.9, 0.95, 0.1, 0.05, 0.5]
