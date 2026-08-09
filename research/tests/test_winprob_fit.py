"""Tests for the win-probability fit.

Two properties carry most of the weight here:

- **Game-wise holdout.** A position-wise split silently inflates every metric, and
  the inflation looks like success. It has to be impossible for a game to appear on
  both sides of the split.
- **Coefficient recovery.** The fitter is hand-written Newton-IRLS rather than
  scikit-learn (the target is a continuous score, not a class label), so it needs
  to be shown to actually find the optimum.
"""

from __future__ import annotations

import numpy as np
import pytest

from swindlefish.winprob.fit import (
    FEATURE_NAMES,
    FitResult,
    _sigmoid,
    build_features,
    fit,
    fit_monotone,
    log_loss,
    max_calibration_error,
    monotone_constraint_rows,
    predict,
    reliability,
    split_by_game,
)
from swindlefish.winprob.model import FittedWinProb, WinProbModel


def _synthetic(n: int, seed: int = 0):
    """A dataset generated from known coefficients, for recovery tests."""
    rng = np.random.default_rng(seed)
    eval_cp = rng.normal(0, 300, n)
    stm_rating = rng.integers(600, 2600, n)
    opp_rating = rng.integers(600, 2600, n)
    stm_clock = rng.exponential(120, n)
    opp_clock = rng.exponential(120, n)
    is_mate = rng.uniform(size=n) < 0.06
    features = build_features(
        eval_cp, stm_rating, opp_rating, stm_clock, opp_clock, is_mate
    )
    true = np.array(
        [0.9, 0.5, 0.3, -0.2, 0.15, -0.6, 0.4, 0.8, 0.2, -0.3, 0.5, -0.1, 0.25, 0.1]
    )
    probabilities = _sigmoid(features @ true + 0.05)
    target = (rng.uniform(size=n) < probabilities).astype(float)
    return features, target, probabilities, true


class TestSigmoid:
    def test_matches_reference_in_the_middle(self):
        z = np.array([-2.0, -0.5, 0.0, 0.5, 2.0])
        assert _sigmoid(z) == pytest.approx(1 / (1 + np.exp(-z)))

    def test_stable_at_extremes(self):
        # The naive form overflows here; this is why the branchless version exists.
        out = _sigmoid(np.array([-800.0, 800.0]))
        assert out[0] == pytest.approx(0.0)
        assert out[1] == pytest.approx(1.0)
        assert np.all(np.isfinite(out))


class TestBuildFeatures:
    def test_feature_count_matches_names(self):
        features = build_features(*(np.array([0.0]),) * 5)
        assert features.shape[1] == len(FEATURE_NAMES)

    def test_clamps_mate_scores(self):
        # Mate arrives as +/-10000cp. Unclamped it would dominate the fit.
        clamped = build_features(
            np.array([10_000]), *(np.array([1600]),) * 2, *(np.array([60.0]),) * 2
        )
        at_limit = build_features(
            np.array([1000]), *(np.array([1600]),) * 2, *(np.array([60.0]),) * 2
        )
        assert clamped[0, 0] == at_limit[0, 0]

    def test_negative_clock_does_not_produce_nan(self):
        # Clocks can go slightly negative in the source data on the flagging move.
        features = build_features(np.array([0]), *(np.array([1600]),) * 2, *(np.array([-5.0]),) * 2)
        assert np.all(np.isfinite(features))

    def test_equal_players_with_equal_clocks_have_no_level_shift(self):
        # The asymmetry terms are differences, so a symmetric position must give
        # exactly 0 for both — otherwise an even position would not be 50%.
        features = build_features(np.array([0]), *(np.array([1500]),) * 2, *(np.array([30.0]),) * 2)
        panic = FEATURE_NAMES.index("panic")
        clock_level = FEATURE_NAMES.index("clock_level")
        rating_diff = FEATURE_NAMES.index("rating_diff")
        assert features[0, panic] == pytest.approx(0.0)
        assert features[0, clock_level] == pytest.approx(0.0)
        assert features[0, rating_diff] == pytest.approx(0.0)


class TestSplitByGame:
    def test_no_game_appears_on_both_sides(self):
        # The invariant the plan calls out explicitly. If this fails, every
        # held-out metric downstream is inflated and looks better than it is.
        game_id = np.repeat(np.arange(500), 20)
        train, test = split_by_game(game_id, test_fraction=0.2, seed=1)
        assert set(game_id[train]).isdisjoint(set(game_id[test]))

    def test_split_covers_every_row_exactly_once(self):
        game_id = np.repeat(np.arange(100), 7)
        train, test = split_by_game(game_id)
        assert np.all(train ^ test)

    def test_roughly_respects_the_requested_fraction(self):
        game_id = np.repeat(np.arange(1000), 10)
        _, test = split_by_game(game_id, test_fraction=0.25, seed=3)
        assert len(set(game_id[test])) == 250

    def test_deterministic_for_a_given_seed(self):
        game_id = np.repeat(np.arange(200), 5)
        a, _ = split_by_game(game_id, seed=7)
        b, _ = split_by_game(game_id, seed=7)
        assert np.array_equal(a, b)


class TestFit:
    def test_recovers_predictions_of_the_generating_model(self):
        # Coefficients themselves are only weakly identified (panic and
        # clock_level correlate at ~0.985), so the meaningful check is that the
        # fitted log-loss matches the oracle's.
        features, target, probabilities, _ = _synthetic(60_000)
        coefficients, intercept = fit(features, target)
        fitted = log_loss(target, predict(features, coefficients, intercept))
        oracle = log_loss(target, probabilities)
        assert fitted <= oracle + 1e-3

    def test_handles_draw_targets(self):
        # Draws are 0.5, not a class. scikit-learn would reject these outright,
        # which is the reason this fitter is hand-written.
        features, _, _, _ = _synthetic(5_000)
        target = np.full(features.shape[0], 0.5)
        coefficients, intercept = fit(features, target)
        assert np.all(np.isfinite(coefficients))
        assert abs(_sigmoid(np.array([intercept]))[0] - 0.5) < 0.05

    def test_converges_on_separable_data(self):
        # Perfectly separable data sends unpenalised logistic coefficients to
        # infinity. The ridge must keep them finite.
        features = np.linspace(-5, 5, 400).reshape(-1, 1)
        target = (features[:, 0] > 0).astype(float)
        coefficients, intercept = fit(features, target, l2=1e-3)
        assert np.all(np.isfinite(coefficients))
        assert np.all(np.isfinite([intercept]))


class TestReliability:
    def test_perfect_predictions_have_no_calibration_error(self):
        rng = np.random.default_rng(0)
        p = rng.uniform(0.05, 0.95, 200_000)
        y = (rng.uniform(size=p.size) < p).astype(float)
        assert max_calibration_error(reliability(y, p)) < 1.0

    def test_detects_a_miscalibrated_model(self):
        rng = np.random.default_rng(0)
        p = rng.uniform(0.05, 0.95, 100_000)
        y = (rng.uniform(size=p.size) < p).astype(float)
        # Systematically overconfident by 20pp.
        assert max_calibration_error(reliability(y, np.clip(p + 0.2, 0, 1))) > 10.0

    def test_bins_are_populated(self):
        rng = np.random.default_rng(0)
        p = rng.uniform(0, 1, 10_000)
        y = (rng.uniform(size=p.size) < p).astype(float)
        assert all(count > 0 for _, _, count in reliability(y, p))


class TestFittedWinProb:
    def _model(self):
        features, target, _, _ = _synthetic(20_000)
        coefficients, intercept = fit(features, target)
        return FittedWinProb(coefficients, intercept)

    def test_satisfies_protocol(self):
        assert isinstance(self._model(), WinProbModel)

    def test_predictions_are_probabilities(self):
        model = self._model()
        for cp in (-10_000, -500, 0, 500, 10_000):
            assert 0.0 <= model.predict(cp) <= 1.0

    def test_monotonic_in_eval(self):
        model = self._model()
        scores = [model.predict(cp) for cp in range(-1000, 1001, 50)]
        assert scores == sorted(scores)

    def test_responds_to_clock(self):
        # The property that distinguishes this from both baselines.
        model = self._model()
        a = model.predict(-400, 1400, 1400, stm_clock=5.0, opp_clock=300.0)
        b = model.predict(-400, 1400, 1400, stm_clock=300.0, opp_clock=5.0)
        assert a != b

    def test_missing_artifact_explains_how_to_regenerate(self, tmp_path):
        # What a fresh clone hits: data/ is gitignored, so there is no fitted model
        # until one is built. The error has to say so rather than surfacing a bare
        # FileNotFoundError from inside the JSON reader.
        with pytest.raises(FileNotFoundError, match="scripts/fit_winprob.py"):
            FittedWinProb.load(tmp_path / "absent.json")

    def test_round_trips_through_json(self, tmp_path):
        features, target, _, _ = _synthetic(5_000)
        coefficients, intercept = fit(features, target)
        path = tmp_path / "fit.json"
        FitResult(
            coefficients=coefficients.tolist(),
            intercept=intercept,
            feature_names=list(FEATURE_NAMES),
            n_train=1,
            n_test=1,
            n_train_games=1,
            n_test_games=1,
            train_log_loss=0.5,
            test_log_loss=0.5,
        ).to_json(path)

        loaded = FittedWinProb.load(path)
        direct = FittedWinProb(coefficients, intercept)
        assert loaded.predict(-300, 1200, 1200, 30.0, 30.0) == pytest.approx(
            direct.predict(-300, 1200, 1200, 30.0, 30.0)
        )


class TestScrambleAndMateFeatures:
    """The three defects this feature set exists to close.

    Feature *order* is asserted explicitly: `coefficients.ts` and `goldens.json` are
    positional, so a reordering here is a silent cross-language corruption.
    """

    def test_feature_names_are_in_documented_order(self):
        assert FEATURE_NAMES == (
            "eval",
            "eval:clock",
            "eval:rating",
            "eval:opp_clock",
            "eval:rating_diff",
            "panic",
            "clock_level",
            "rating_diff",
            "eval:scramble",
            "scramble_level",
            "mate",
            "mate:panic",
            "mate:scramble",
            "eval:rating2",
        )

    def test_design_matrix_width_matches_feature_names(self):
        features = build_features(
            np.array([100]), np.array([1600]), np.array([1600]),
            np.array([60.0]), np.array([60.0]), np.array([False]),
        )
        assert features.shape == (1, len(FEATURE_NAMES))

    def test_mate_features_are_zero_for_non_mate_rows(self):
        features = build_features(
            np.array([-1000]), np.array([1600]), np.array([1600]),
            np.array([12.0]), np.array([59.0]), np.array([False]),
        )
        assert features[0, 10] == 0.0
        assert features[0, 11] == 0.0
        assert features[0, 12] == 0.0

    def test_mate_sign_follows_eval_sign(self):
        against = build_features(
            np.array([-10000]), np.array([1600]), np.array([1600]),
            np.array([12.0]), np.array([59.0]), np.array([True]),
        )
        for_us = build_features(
            np.array([10000]), np.array([1600]), np.array([1600]),
            np.array([12.0]), np.array([59.0]), np.array([True]),
        )
        assert against[0, 10] == -1.0
        assert for_us[0, 10] == 1.0

    def test_mate_and_clamped_cp_are_now_distinguishable(self):
        """The defect in one assertion: these two rows used to be identical."""
        mate = build_features(
            np.array([-10000]), np.array([1002]), np.array([990]),
            np.array([12.0]), np.array([59.0]), np.array([True]),
        )
        deep_cp = build_features(
            np.array([-10000]), np.array([1002]), np.array([990]),
            np.array([12.0]), np.array([59.0]), np.array([False]),
        )
        assert not np.allclose(mate, deep_cp)

    def test_scramble_term_resolves_inside_ten_seconds(self):
        """tau=15 must separate 3s from 10s far better than tau=120 does."""
        at_3 = build_features(
            np.array([400]), np.array([1600]), np.array([1600]),
            np.array([3.0]), np.array([300.0]), np.array([False]),
        )
        at_10 = build_features(
            np.array([400]), np.array([1600]), np.array([1600]),
            np.array([10.0]), np.array([300.0]), np.array([False]),
        )
        scramble_gap = abs(at_3[0, 8] - at_10[0, 8])
        legacy_gap = abs(at_3[0, 1] - at_10[0, 1])
        assert scramble_gap > 2 * legacy_gap

    def test_symmetric_position_is_exactly_half_for_any_coefficients(self):
        """Level terms are player differences, so symmetry cannot depend on the fit."""
        rng = np.random.default_rng(0)
        coefficients = rng.normal(0, 1, len(FEATURE_NAMES))
        features = build_features(
            np.array([0]), np.array([1500]), np.array([1500]),
            np.array([31.0]), np.array([31.0]), np.array([False]),
        )
        assert predict(features, coefficients, 0.0)[0] == pytest.approx(0.5)

    def test_clamp_still_applies_to_non_mate_evals(self):
        at_clamp = build_features(
            np.array([1000]), np.array([1600]), np.array([1600]),
            np.array([60.0]), np.array([60.0]), np.array([False]),
        )
        beyond = build_features(
            np.array([5000]), np.array([1600]), np.array([1600]),
            np.array([60.0]), np.array([60.0]), np.array([False]),
        )
        assert np.allclose(at_clamp, beyond)


class TestFittedWinProbMateArgument:
    def test_predict_accepts_is_mate_and_it_changes_the_answer(self):
        rng = np.random.default_rng(1)
        model = FittedWinProb(rng.normal(0, 0.5, len(FEATURE_NAMES)), 0.0)
        without = model.predict(-10000, 1002, 990, 12.0, 59.0, is_mate=False)
        with_mate = model.predict(-10000, 1002, 990, 12.0, 59.0, is_mate=True)
        assert without != with_mate

    def test_is_mate_defaults_to_false(self):
        rng = np.random.default_rng(1)
        model = FittedWinProb(rng.normal(0, 0.5, len(FEATURE_NAMES)), 0.0)
        assert model.predict(-500, 1600, 1600, 60.0, 60.0) == model.predict(
            -500, 1600, 1600, 60.0, 60.0, is_mate=False
        )


class TestRatingCurvature:
    def test_feature_count_is_fourteen_with_rating_squared_last(self):
        assert len(FEATURE_NAMES) == 14
        assert FEATURE_NAMES[13] == "eval:rating2"

    def test_rating_squared_is_symmetric_about_the_centre(self):
        """1600 is the centre, so +-400 must give the same curvature term."""
        low = build_features(
            np.array([300]), np.array([1200]), np.array([1600]),
            np.array([60.0]), np.array([60.0]), np.array([False]),
        )
        high = build_features(
            np.array([300]), np.array([2000]), np.array([1600]),
            np.array([60.0]), np.array([60.0]), np.array([False]),
        )
        assert low[0, 13] == pytest.approx(high[0, 13])

    def test_rating_squared_vanishes_at_the_centre(self):
        centred = build_features(
            np.array([300]), np.array([1600]), np.array([1600]),
            np.array([60.0]), np.array([60.0]), np.array([False]),
        )
        assert centred[0, 13] == pytest.approx(0.0)

    def test_rating_curvature_is_a_slope_term_so_it_vanishes_at_zero_eval(self):
        at_zero = build_features(
            np.array([0]), np.array([2200]), np.array([1600]),
            np.array([60.0]), np.array([60.0]), np.array([False]),
        )
        assert at_zero[0, 13] == pytest.approx(0.0)


class TestMonotoneFit:
    """The no-inversion constraint.

    Not a shape constraint. The empirical curve at <=1000 rated with <10s really is
    nearly flat (0.234 down ten pawns against 0.375 up ten pawns, n~5,900), and the
    fit is allowed to say so. What it may not do is invert -- report a lost position
    as better than a won one -- which the unconstrained 14-feature fit did at sparse
    corners, predicting 69.6% when down ten pawns at rating 800 with 1s.
    """

    def _grid_curves(self, coefficients, intercept, ratings=(800, 1600, 2800),
                     clocks=(1.0, 15.0, 300.0)):
        for rating in ratings:
            for clock in clocks:
                cps = np.arange(-1000, 1001, 100)
                n = len(cps)
                features = build_features(
                    cps, np.full(n, rating), np.full(n, rating),
                    np.full(n, clock, dtype=float), np.full(n, clock, dtype=float),
                    np.zeros(n, dtype=bool),
                )
                yield rating, clock, predict(features, coefficients, intercept)

    def test_constrained_fit_is_monotonic_where_unconstrained_is_not(self):
        """A synthetic near-flat region reproduces the inversion, and the fit fixes it."""
        rng = np.random.default_rng(0)
        n = 40_000
        eval_cp = rng.normal(0, 400, n)
        # Half the rows are low-rated scrambles whose outcome barely depends on eval.
        low = rng.uniform(size=n) < 0.5
        stm_rating = np.where(low, rng.integers(600, 1000, n), rng.integers(1400, 2200, n))
        stm_clock = np.where(low, rng.uniform(0.5, 8.0, n), rng.uniform(60.0, 600.0, n))
        opp_clock = stm_clock.copy()
        is_mate = np.zeros(n, dtype=bool)
        features = build_features(
            eval_cp, stm_rating, stm_rating, stm_clock, opp_clock, is_mate
        )
        # Flat truth for the scramble rows, sharp truth for the rest.
        z = np.where(low, 0.02 * np.clip(eval_cp, -1000, 1000) / 100.0,
                     1.2 * np.clip(eval_cp, -1000, 1000) / 100.0)
        target = (rng.uniform(size=n) < _sigmoid(z)).astype(float)

        coefficients, intercept = fit_monotone(features, target)
        for rating, clock, curve in self._grid_curves(coefficients, intercept):
            assert np.all(np.diff(curve) >= -1e-9), f"inverted at {rating}/{clock}s"

    def test_constrained_fit_still_allows_a_flat_curve(self):
        """Monotone must not mean steep: a genuinely flat region stays flat."""
        rng = np.random.default_rng(1)
        n = 30_000
        eval_cp = rng.normal(0, 400, n)
        stm_rating = np.full(n, 800)
        stm_clock = rng.uniform(0.5, 8.0, n)
        features = build_features(
            eval_cp, stm_rating, stm_rating, stm_clock, stm_clock, np.zeros(n, dtype=bool)
        )
        target = (
            rng.uniform(size=n) < _sigmoid(0.02 * np.clip(eval_cp, -1000, 1000) / 100.0)
        ).astype(float)
        coefficients, intercept = fit_monotone(features, target)

        cps = np.array([-1000, 1000])
        flat = build_features(
            cps, np.full(2, 800), np.full(2, 800),
            np.full(2, 5.0), np.full(2, 5.0), np.zeros(2, dtype=bool),
        )
        curve = predict(flat, coefficients, intercept)
        # The span across twenty pawns must stay small -- forcing steepness here
        # would be overriding the data, which is exactly what we do not want.
        assert curve[1] - curve[0] < 0.35

    def test_is_deterministic(self):
        """Same input, same coefficients -- goldens and coefficients.ts depend on it."""
        rng = np.random.default_rng(2)
        features = build_features(
            rng.normal(0, 300, 5_000), rng.integers(800, 2200, 5_000),
            rng.integers(800, 2200, 5_000), rng.uniform(1, 300, 5_000),
            rng.uniform(1, 300, 5_000), np.zeros(5_000, dtype=bool),
        )
        target = (rng.uniform(size=5_000) < 0.5).astype(float)
        a = fit_monotone(features, target)
        b = fit_monotone(features, target)
        assert np.array_equal(a[0], b[0])
        assert a[1] == b[1]

    def test_matches_unconstrained_when_no_constraint_binds(self):
        """With an easy, already-monotone problem the penalty must not distort the fit."""
        features, target, _, _ = _synthetic(20_000)
        plain = fit(features, target)
        constrained = fit_monotone(features, target)
        assert log_loss(target, predict(features, *constrained)) <= log_loss(
            target, predict(features, *plain)
        ) + 5e-3

    def test_accepts_a_zero_delta_external_feature(self):
        features, target, _, _ = _synthetic(5_000, seed=4)
        external = np.log1p(np.arange(len(features)) % 21)[:, None]
        base_constraints = monotone_constraint_rows()
        constraints = np.column_stack(
            [base_constraints, np.zeros(len(base_constraints))]
        )

        coefficients, _intercept = fit_monotone(
            np.column_stack([features, external]),
            target,
            constraint_rows=constraints,
        )

        assert len(coefficients) == len(FEATURE_NAMES) + 1

    def test_rejects_constraint_width_mismatch(self):
        features, target, _, _ = _synthetic(100, seed=5)
        with pytest.raises(ValueError, match="constraint columns"):
            fit_monotone(features, target, constraint_rows=np.zeros((2, 3)))
