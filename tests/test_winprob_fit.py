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
    log_loss,
    max_calibration_error,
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
    features = build_features(eval_cp, stm_rating, opp_rating, stm_clock, opp_clock)
    true = np.array([0.9, 0.5, 0.3, -0.2, 0.15, -0.6, 0.4, 0.8])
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
        features = build_features(
            np.array([0]), *(np.array([1600]),) * 2, *(np.array([-5.0]),) * 2
        )
        assert np.all(np.isfinite(features))

    def test_equal_players_with_equal_clocks_have_no_level_shift(self):
        # The asymmetry terms are differences, so a symmetric position must give
        # exactly 0 for both — otherwise an even position would not be 50%.
        features = build_features(
            np.array([0]), *(np.array([1500]),) * 2, *(np.array([30.0]),) * 2
        )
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
