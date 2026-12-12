"""Tests for the selectable v3 feature set (Plan 001, step 2).

Every expected value below is computed from the plan's formulas, not from a run:

- every clock transform reads `t = clock + 40 * increment`, for both players;
- `base_fraction = clip(stm_clock / b, 0, 1.5) - clip(opp_clock / b, 0, 1.5)`;
- `eval:base_fraction = ev * clip(stm_clock / b, 0, 1.5)`;
- `b = max(base, 15)`, and the two new features follow index 13.

The v2 set must stay bit-identical: shipped coefficients, `app/` goldens and every
existing caller read it positionally.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from swindlefish.winprob.fit import (
    FEATURE_NAMES,
    FEATURE_NAMES_V3,
    _sigmoid,
    build_features,
    feature_names,
    fit_monotone,
    monotone_constraint_rows,
    predict,
)


def _row(
    eval_cp=0.0,
    stm_rating=1600,
    opp_rating=1600,
    stm_clock=60.0,
    opp_clock=60.0,
    is_mate=False,
    **kwargs,
):
    return build_features(
        np.array([eval_cp], dtype=np.float64),
        np.array([stm_rating]),
        np.array([opp_rating]),
        np.array([stm_clock], dtype=np.float64),
        np.array([opp_clock], dtype=np.float64),
        np.array([is_mate]),
        **kwargs,
    )[0]


def _v3(base=180, increment=0, **kwargs):
    return _row(
        feature_set="v3",
        base_seconds=np.array([base]),
        increment=np.array([increment]),
        **kwargs,
    )


def _reference_v2(eval_cp, stm_rating, opp_rating, stm_clock, opp_clock, is_mate):
    """ADR 018's fourteen features, transcribed from fit.py before step 2."""
    ev = np.clip(eval_cp.astype(np.float64), -1000.0, 1000.0) / 100.0
    stm_r = (stm_rating.astype(np.float64) - 1600.0) / 1000.0
    opp_r = (opp_rating.astype(np.float64) - 1600.0) / 1000.0
    rating_diff = stm_r - opp_r
    stm_c = np.tanh(np.maximum(stm_clock, 0.0) / 120.0)
    opp_c = np.tanh(np.maximum(opp_clock, 0.0) / 120.0)
    panic = np.exp(-np.maximum(stm_clock, 0.0) / 60.0)
    opp_panic = np.exp(-np.maximum(opp_clock, 0.0) / 60.0)
    stm_scramble = np.tanh(np.maximum(stm_clock, 0.0) / 15.0)
    stm_scramble_level = np.exp(-np.maximum(stm_clock, 0.0) / 15.0)
    opp_scramble_level = np.exp(-np.maximum(opp_clock, 0.0) / 15.0)
    mate_sign = np.where(is_mate, np.sign(eval_cp.astype(np.float64)), 0.0)
    return np.column_stack(
        [
            ev,
            ev * stm_c,
            ev * stm_r,
            ev * opp_c,
            ev * rating_diff,
            panic - opp_panic,
            stm_c - opp_c,
            rating_diff,
            ev * stm_scramble,
            stm_scramble_level - opp_scramble_level,
            mate_sign,
            mate_sign * panic,
            mate_sign * stm_scramble_level,
            ev * stm_r**2,
        ]
    )


def _random_inputs(n=50_000, seed=7):
    rng = np.random.default_rng(seed)
    return (
        rng.normal(0, 600, n).round(),
        rng.integers(400, 3200, n),
        rng.integers(400, 3200, n),
        rng.uniform(-5, 3000, n),
        rng.uniform(-5, 3000, n),
        rng.uniform(size=n) < 0.1,
    )


class TestV2IsUnchanged:
    def test_default_is_bit_identical_to_the_adr018_formulas(self):
        inputs = _random_inputs()
        assert np.array_equal(build_features(*inputs), _reference_v2(*inputs))

    def test_explicit_v2_is_bit_identical_to_the_default(self):
        inputs = _random_inputs(seed=8)
        assert np.array_equal(build_features(*inputs, feature_set="v2"), build_features(*inputs))

    def test_v2_names_are_still_fourteen(self):
        assert feature_names() == FEATURE_NAMES
        assert feature_names("v2") == FEATURE_NAMES
        assert len(FEATURE_NAMES) == 14

    def test_v2_rejects_increment_and_base(self):
        # Silently ignoring them would let a caller believe it fitted v3.
        with pytest.raises(ValueError, match="v3"):
            _row(base_seconds=np.array([180]), increment=np.array([2]))

    def test_default_monotone_grid_is_unchanged(self):
        assert np.array_equal(monotone_constraint_rows(), monotone_constraint_rows("v2"))
        assert monotone_constraint_rows().shape[1] == 14

    def test_unknown_feature_set_is_rejected(self):
        with pytest.raises(ValueError, match="feature_set"):
            _row(feature_set="v4")


class TestV3Names:
    def test_two_features_are_appended_after_index_13(self):
        assert FEATURE_NAMES_V3[:14] == FEATURE_NAMES
        assert FEATURE_NAMES_V3[14:] == ("base_fraction", "eval:base_fraction")
        assert feature_names("v3") == FEATURE_NAMES_V3

    def test_design_matrix_width_matches_names(self):
        assert _v3().shape == (16,)

    def test_requires_increment_and_base(self):
        with pytest.raises(ValueError, match="base_seconds"):
            _row(feature_set="v3")
        with pytest.raises(ValueError, match="increment"):
            _row(feature_set="v3", base_seconds=np.array([180]))


class TestIncrementCredit:
    def test_zero_increment_leaves_the_first_fourteen_equal_to_v2(self):
        kwargs = dict(eval_cp=240, stm_rating=1100, opp_rating=1900, stm_clock=7, opp_clock=95)
        assert np.array_equal(_v3(increment=0, **kwargs)[:14], _row(**kwargs))

    def test_every_clock_transform_reads_clock_plus_forty_increments(self):
        # 5s + 40 * 2 = 85s for the mover, 30s + 80 = 110s for the opponent.
        row = _v3(base=180, increment=2, eval_cp=300, stm_clock=5, opp_clock=30, is_mate=False)
        index = FEATURE_NAMES.index
        ev = 3.0
        assert row[index("eval:clock")] == pytest.approx(ev * math.tanh(85 / 120))
        assert row[index("eval:opp_clock")] == pytest.approx(ev * math.tanh(110 / 120))
        assert row[index("panic")] == pytest.approx(math.exp(-85 / 60) - math.exp(-110 / 60))
        assert row[index("clock_level")] == pytest.approx(
            math.tanh(85 / 120) - math.tanh(110 / 120)
        )
        assert row[index("eval:scramble")] == pytest.approx(ev * math.tanh(85 / 15))
        assert row[index("scramble_level")] == pytest.approx(
            math.exp(-85 / 15) - math.exp(-110 / 15)
        )

    def test_mate_clock_terms_read_the_credited_clock_too(self):
        row = _v3(base=60, increment=1, eval_cp=-10_000, stm_clock=4, opp_clock=50, is_mate=True)
        index = FEATURE_NAMES.index
        assert row[index("mate")] == -1.0
        assert row[index("mate:panic")] == pytest.approx(-math.exp(-44 / 60))
        assert row[index("mate:scramble")] == pytest.approx(-math.exp(-44 / 15))

    def test_credited_v3_equals_v2_fed_the_credited_clock(self):
        inputs = _random_inputs(n=2_000, seed=9)
        increment = np.random.default_rng(10).integers(0, 30, 2_000)
        base = np.full(2_000, 300)
        v3 = build_features(*inputs, feature_set="v3", base_seconds=base, increment=increment)
        eval_cp, stm_r, opp_r, stm_c, opp_c, mate = inputs
        credited = build_features(
            eval_cp, stm_r, opp_r, stm_c + 40.0 * increment, opp_c + 40.0 * increment, mate
        )
        assert np.allclose(v3[:, :14], credited, rtol=0, atol=1e-15)


class TestBaseFraction:
    def test_difference_and_slope_terms(self):
        # 90/60 = 1.5, 30/60 = 0.5; eval +200cp = 2 pawns.
        row = _v3(base=60, eval_cp=200, stm_clock=90, opp_clock=30)
        assert row[14] == pytest.approx(1.5 - 0.5)
        assert row[15] == pytest.approx(2.0 * 1.5)

    def test_fraction_is_capped_at_one_and_a_half(self):
        # 300/60 = 5 caps at 1.5 for both sides, so the difference is 0.
        row = _v3(base=60, eval_cp=-100, stm_clock=300, opp_clock=120)
        assert row[14] == pytest.approx(0.0)
        assert row[15] == pytest.approx(-1.0 * 1.5)

    def test_negative_clock_floors_at_zero(self):
        row = _v3(base=60, eval_cp=100, stm_clock=-2, opp_clock=30)
        assert row[14] == pytest.approx(0.0 - 0.5)
        assert row[15] == pytest.approx(0.0)
        assert np.all(np.isfinite(row))

    @pytest.mark.parametrize("base", [0, 10, 15])
    def test_small_bases_use_fifteen_seconds(self, base):
        # 0+1 is a legal Lichess control; max(base, 15) keeps the ratio finite.
        row = _v3(base=base, increment=1, eval_cp=100, stm_clock=9, opp_clock=3)
        assert row[14] == pytest.approx(9 / 15 - 3 / 15)
        assert row[15] == pytest.approx(1.0 * 9 / 15)

    def test_fraction_reads_the_raw_clock_not_the_credited_one(self):
        # The plan lists four transforms for the credit; the fraction is of the base
        # the player started with. 30/60 = 0.5, not (30 + 200)/60 capped at 1.5.
        row = _v3(base=60, increment=5, eval_cp=100, stm_clock=30, opp_clock=30)
        assert row[15] == pytest.approx(0.5)

    def test_symmetric_position_is_exactly_half_for_any_coefficients(self):
        row = _v3(base=180, increment=2, eval_cp=0, stm_clock=40, opp_clock=40)
        rng = np.random.default_rng(11)
        for _ in range(5):
            coefficients = rng.normal(0, 3, 16)
            assert predict(row[None, :], coefficients, 0.0)[0] == pytest.approx(0.5)


class TestV3Monotone:
    def test_grid_has_v3_width_and_covers_increment_and_base(self):
        rows = monotone_constraint_rows("v3")
        assert rows.shape[1] == 16
        assert len(rows) > len(monotone_constraint_rows())

    def test_default_constraint_rejects_v3_width(self):
        features = np.zeros((10, 16))
        with pytest.raises(ValueError, match="constraint columns"):
            fit_monotone(features, np.full(10, 0.5))

    def test_constrained_v3_fit_does_not_invert(self):
        """The ADR 018 inversion setup, with v3 inputs: the fit must stay monotone."""
        rng = np.random.default_rng(12)
        n = 40_000
        eval_cp = rng.normal(0, 400, n)
        low = rng.uniform(size=n) < 0.5
        stm_rating = np.where(low, rng.integers(600, 1000, n), rng.integers(1400, 2200, n))
        stm_clock = np.where(low, rng.uniform(0.5, 8.0, n), rng.uniform(60.0, 600.0, n))
        base = rng.choice([60, 180, 600], n)
        increment = rng.choice([0, 0, 2], n)
        features = build_features(
            eval_cp,
            stm_rating,
            stm_rating,
            stm_clock,
            stm_clock.copy(),
            np.zeros(n, dtype=bool),
            feature_set="v3",
            base_seconds=base,
            increment=increment,
        )
        z = np.where(
            low,
            0.02 * np.clip(eval_cp, -1000, 1000) / 100.0,
            1.2 * np.clip(eval_cp, -1000, 1000) / 100.0,
        )
        target = (rng.uniform(size=n) < _sigmoid(z)).astype(float)

        coefficients, intercept = fit_monotone(features, target, feature_set="v3")

        assert len(coefficients) == 16
        cps = np.arange(-1000, 1001, 100)
        m = len(cps)
        for rating in (800, 1600, 2400):
            for clock in (1.0, 5.0, 60.0):
                for inc in (0, 2):
                    for b in (0, 60, 600):
                        grid = build_features(
                            cps,
                            np.full(m, rating),
                            np.full(m, rating),
                            np.full(m, clock),
                            np.full(m, clock),
                            np.zeros(m, dtype=bool),
                            feature_set="v3",
                            base_seconds=np.full(m, b),
                            increment=np.full(m, inc),
                        )
                        curve = predict(grid, coefficients, intercept)
                        assert np.all(np.diff(curve) >= -1e-9), (rating, clock, inc, b)


def _flag(feature_set, base=180, increment=0, **kwargs):
    return _row(
        feature_set=feature_set,
        base_seconds=np.array([base]),
        increment=np.array([increment]),
        **kwargs,
    )


class TestV31Candidates:
    """Plan 001 v3.1: raw-clock flag terms, pre-registered before any fit."""

    def test_names_append_after_v3(self):
        assert feature_names("v3_flag")[:16] == feature_names("v3")
        assert feature_names("v3_flag")[16:] == ("eval:flag", "flag_level")
        assert feature_names("v3_flag_inc")[:16] == feature_names("v3")
        assert len(feature_names("v3_flag_inc")) == 20

    def test_first_sixteen_equal_v3(self):
        kwargs = dict(eval_cp=350, stm_clock=4.0, opp_clock=30.0, base=60, increment=1)
        v3 = _v3(**kwargs)
        assert np.array_equal(_flag("v3_flag", **kwargs)[:16], v3)
        assert np.array_equal(_flag("v3_flag_inc", **kwargs)[:16], v3)

    def test_flag_pair_reads_the_raw_clock_with_a_five_second_scale(self):
        row = _flag("v3_flag", eval_cp=350, stm_clock=4.0, opp_clock=30.0, increment=2)
        f_stm, f_opp = np.exp(-4.0 / 5.0), np.exp(-30.0 / 5.0)
        assert row[16] == pytest.approx(3.5 * f_stm)
        assert row[17] == pytest.approx(f_stm - f_opp)

    def test_negative_clock_floors_at_zero(self):
        row = _flag("v3_flag", eval_cp=100, stm_clock=-2.0, opp_clock=30.0)
        assert row[16] == pytest.approx(1.0)

    def test_increment_split_routes_the_pair_by_increment(self):
        kwargs = dict(eval_cp=350, stm_clock=4.0, opp_clock=30.0)
        no_inc = _flag("v3_flag_inc", increment=0, **kwargs)
        with_inc = _flag("v3_flag_inc", increment=2, **kwargs)
        pair_no_inc = _flag("v3_flag", increment=0, **kwargs)[16:]
        pair_inc = _flag("v3_flag", increment=2, **kwargs)[16:]
        assert np.array_equal(no_inc[16:18], pair_no_inc)
        assert np.array_equal(no_inc[18:20], [0.0, 0.0])
        assert np.array_equal(with_inc[16:18], [0.0, 0.0])
        assert np.array_equal(with_inc[18:20], pair_inc)

    @pytest.mark.parametrize("feature_set,width", [("v3_flag", 18), ("v3_flag_inc", 20)])
    def test_symmetric_position_is_exactly_half(self, feature_set, width):
        row = _flag(feature_set, increment=2, eval_cp=0, stm_clock=3, opp_clock=3)
        rng = np.random.default_rng(13)
        for _ in range(5):
            assert predict(row[None, :], rng.normal(0, 3, width), 0.0)[0] == pytest.approx(0.5)

    @pytest.mark.parametrize("feature_set,width", [("v3_flag", 18), ("v3_flag_inc", 20)])
    def test_monotone_grid_matches_the_width(self, feature_set, width):
        rows = monotone_constraint_rows(feature_set)
        assert rows.shape == (len(monotone_constraint_rows("v3")), width)


class TestV33Candidates:
    """Plan 001 v3.3: E1 to E3 append low-clock terms to C2 (`v3_flag_inc`)."""

    def _build(self, feature_set, **overrides):
        from swindlefish.winprob.fit import build_features

        args = {
            "eval_cp": np.array([300.0, 300.0, -500.0, 300.0]),
            "stm_rating": np.array([1100.0, 2100.0, 1100.0, 1100.0]),
            "opp_rating": np.array([1100.0, 2100.0, 1100.0, 1100.0]),
            "stm_clock": np.array([2.0, 2.0, 4.0, 2.0]),
            "opp_clock": np.array([3.0, 3.0, 60.0, 3.0]),
            "base_seconds": np.array([60.0, 60.0, 60.0, 60.0]),
            "increment": np.array([0.0, 0.0, 0.0, 2.0]),
        } | overrides
        return build_features(
            args["eval_cp"], args["stm_rating"], args["opp_rating"], args["stm_clock"],
            args["opp_clock"], np.zeros(4, dtype=bool), feature_set=feature_set,
            base_seconds=args["base_seconds"], increment=args["increment"],
        )  # fmt: skip

    def test_names_extend_c2(self):
        from swindlefish.winprob.fit import FEATURE_NAMES_V3_FLAG_INC, feature_names

        assert feature_names("v3_flag_inc_r") == (
            *FEATURE_NAMES_V3_FLAG_INC,
            "eval:flag:no_inc:rating",
        )
        assert feature_names("v3_flag_inc_m") == (
            *FEATURE_NAMES_V3_FLAG_INC,
            "eval:mutual_flag:no_inc",
        )
        assert feature_names("v3_flag_inc_rm") == (
            *FEATURE_NAMES_V3_FLAG_INC, "eval:flag:no_inc:rating", "eval:mutual_flag:no_inc",
        )  # fmt: skip

    def test_first_twenty_columns_are_c2(self):
        c2 = self._build("v3_flag_inc")
        for name in ("v3_flag_inc_r", "v3_flag_inc_m", "v3_flag_inc_rm"):
            np.testing.assert_array_equal(self._build(name)[:, :20], c2)

    def test_rating_term(self):
        from swindlefish.winprob.fit import FLAG_CLOCK_TAU, RATING_CENTRE, RATING_SCALE

        col = self._build("v3_flag_inc_r")[:, 20]
        ev = np.array([3.0, 3.0, -5.0, 3.0])
        flag = np.exp(-np.array([2.0, 2.0, 4.0, 2.0]) / FLAG_CLOCK_TAU)
        r = (np.array([1100.0, 2100.0, 1100.0, 1100.0]) - RATING_CENTRE) / RATING_SCALE
        no_inc = np.array([1.0, 1.0, 1.0, 0.0])
        np.testing.assert_allclose(col, ev * flag * no_inc * r)

    def test_mutual_term_reads_raw_clocks_for_both_players(self):
        from swindlefish.winprob.fit import FLAG_CLOCK_TAU

        col = self._build("v3_flag_inc_m")[:, 20]
        ev = np.array([3.0, 3.0, -5.0, 3.0])
        stm = np.exp(-np.array([2.0, 2.0, 4.0, 2.0]) / FLAG_CLOCK_TAU)
        opp = np.exp(-np.array([3.0, 3.0, 60.0, 3.0]) / FLAG_CLOCK_TAU)
        np.testing.assert_allclose(col, ev * stm * opp * np.array([1.0, 1.0, 1.0, 0.0]))

    def test_both_terms_in_order(self):
        both = self._build("v3_flag_inc_rm")
        np.testing.assert_array_equal(both[:, 20], self._build("v3_flag_inc_r")[:, 20])
        np.testing.assert_array_equal(both[:, 21], self._build("v3_flag_inc_m")[:, 20])

    def test_monotone_grid_covers_the_new_columns(self):
        from swindlefish.winprob.fit import monotone_constraint_rows

        rows = monotone_constraint_rows("v3_flag_inc_rm")
        assert rows.shape == (34560, 22)
        assert np.abs(rows[:, 20]).max() > 0
        assert np.abs(rows[:, 21]).max() > 0
