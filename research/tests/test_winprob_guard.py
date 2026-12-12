"""Plan 001 v3.4: the dense no-inversion grid and the prediction-time guarantee."""

from __future__ import annotations

import numpy as np
import pytest

from swindlefish.winprob.fit import (
    build_features,
    dense_constraint_rows,
    eval_columns,
    feature_names,
    predict,
    predict_guarded,
)


def _features(eval_cp, feature_set="v3_flag_inc_r", n=None, seed=0):
    rng = np.random.default_rng(seed)
    eval_cp = np.asarray(eval_cp, dtype=np.float64)
    n = eval_cp.size
    extra = (
        {"base_seconds": rng.choice([0, 60, 180, 600], n), "increment": rng.choice([0, 1, 2], n)}
        if feature_set != "v2"
        else {}
    )
    return build_features(
        eval_cp,
        rng.uniform(400, 3200, n),
        rng.uniform(400, 3200, n),
        rng.uniform(0, 60, n),
        rng.uniform(0, 60, n),
        np.zeros(n, dtype=bool),
        feature_set=feature_set,
        **extra,
    )


class TestEvalColumns:
    def test_marks_exactly_the_eval_terms(self):
        names = feature_names("v3_flag_inc_r")
        mask = eval_columns("v3_flag_inc_r")
        assert [n for n, m in zip(names, mask, strict=True) if m] == [
            "eval", "eval:clock", "eval:rating", "eval:opp_clock", "eval:rating_diff",
            "eval:scramble", "eval:rating2", "eval:base_fraction", "eval:flag:no_inc",
            "eval:flag:inc", "eval:flag:no_inc:rating",
        ]  # fmt: skip

    def test_the_logit_is_linear_in_eval_inside_the_clamp(self):
        # The guarantee rests on this: every eval term is ev times a factor that
        # does not depend on ev, and no other term moves with the eval.
        rng = np.random.default_rng(3)
        w = rng.normal(size=len(feature_names("v3_flag_inc_r")))
        for seed in range(5):
            z = [(_features(np.full(1, e), seed=seed) @ w)[0] for e in (-700, -100, 300)]
            assert (z[1] - z[0]) / 600 == pytest.approx((z[2] - z[1]) / 400)


class TestPredictGuarded:
    def test_equals_predict_when_every_slope_is_positive(self):
        n = len(feature_names("v3_flag_inc_r"))
        w = np.zeros(n)
        w[0] = 0.3  # only the plain eval term: slope +0.3 everywhere
        x = _features(np.linspace(-900, 900, 50))
        np.testing.assert_allclose(predict_guarded(x, w, 0.1, "v3_flag_inc_r"), predict(x, w, 0.1))

    def test_a_negative_slope_goes_flat_at_the_level_value(self):
        n = len(feature_names("v3_flag_inc_r"))
        w = np.zeros(n)
        w[0] = -0.3
        w[16] = 0.0
        x = _features(np.array([-800.0, 0.0, 800.0]))
        level = predict(_features(np.zeros(3)), w, 0.2)
        np.testing.assert_allclose(predict_guarded(x, w, 0.2, "v3_flag_inc_r"), level)

    def test_never_falls_as_the_eval_rises(self):
        rng = np.random.default_rng(11)
        n = len(feature_names("v3_flag_inc_r"))
        evals = np.arange(-1000, 1001, 25.0)
        for seed in range(20):
            w = rng.normal(scale=0.5, size=n)
            # Same non-eval inputs along each row: one seed, every eval.
            x = _features(evals, seed=seed)
            x_fixed = np.vstack([_features(np.full(1, e), seed=seed) for e in evals])
            p = predict_guarded(x_fixed, w, 0.0, "v3_flag_inc_r")
            assert (np.diff(p) >= -1e-15).all()
            assert x.shape == x_fixed.shape

    def test_mate_rows_are_guarded_too(self):
        n = len(feature_names("v3_flag_inc_r"))
        w = np.zeros(n)
        w[0] = -0.3
        x = build_features(
            np.array([-10000.0, 10000.0]), np.full(2, 1500.0), np.full(2, 1500.0),
            np.full(2, 30.0), np.full(2, 30.0), np.array([True, True]),
            feature_set="v3_flag_inc_r", base_seconds=np.full(2, 180.0), increment=np.zeros(2),
        )  # fmt: skip
        p = predict_guarded(x, w, 0.0, "v3_flag_inc_r")
        assert p[1] >= p[0]


class TestDenseGrid:
    def test_row_count_for_e1(self):
        assert dense_constraint_rows("v3_flag_inc_r").shape == (748_800, 21)

    def test_v2_grid_has_no_time_control_axis(self):
        assert dense_constraint_rows("v2").shape == (8 * 13 * 5 * 40, 14)

    def test_reaches_the_low_clock_corner(self):
        from swindlefish.winprob.fit import (
            DENSE_INCREMENTS,
            DENSE_RATINGS,
            DENSE_STM_CLOCKS,
        )

        assert 0.0 in DENSE_STM_CLOCKS and 2.0 in DENSE_STM_CLOCKS
        assert 1 in DENSE_INCREMENTS
        assert min(DENSE_RATINGS) == 400 and max(DENSE_RATINGS) == 3200
