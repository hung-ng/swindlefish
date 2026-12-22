"""Fitting, calibration and prediction for the human score model."""

from __future__ import annotations

from itertools import product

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
    features = build_features(eval_cp, stm_rating, opp_rating, stm_clock, opp_clock, is_mate)
    true = np.array([0.9, 0.5, 0.3, -0.2, 0.15, -0.6, 0.4, 0.8, 0.2, -0.3, 0.5, -0.1, 0.25, 0.1])
    probabilities = _sigmoid(features @ true + 0.05)
    target = (rng.uniform(size=n) < probabilities).astype(float)
    return features, target, probabilities


class TestSigmoid:
    def test_matches_reference_in_the_middle(self):
        z = np.array([-2.0, -0.5, 0.0, 0.5, 2.0])
        assert _sigmoid(z) == pytest.approx(1 / (1 + np.exp(-z)))

    def test_stable_at_extremes(self):
        # The naive sigmoid overflows at -800.
        out = _sigmoid(np.array([-800.0, 800.0]))
        assert out[0] == pytest.approx(0.0)
        assert out[1] == pytest.approx(1.0)
        assert np.all(np.isfinite(out))


def test_split_by_game_keeps_whole_games_in_exactly_one_partition():
    game_ids = np.repeat(np.arange(1000), 10)
    train, test = split_by_game(game_ids, test_fraction=0.25, seed=3)
    assert np.all(train ^ test)
    assert set(game_ids[train]).isdisjoint(game_ids[test])
    assert len(set(game_ids[test])) == 250


def test_split_by_game_repeats_for_a_given_seed():
    game_ids = np.repeat(np.arange(200), 5)
    first, _ = split_by_game(game_ids, seed=7)
    second, _ = split_by_game(game_ids, seed=7)
    np.testing.assert_array_equal(first, second)


class TestFit:
    def test_recovers_predictions_of_the_generating_model(self):
        # Coefficients themselves are only weakly identified (panic and
        # clock_level correlate at ~0.985), so the meaningful check is that the
        # fitted log-loss matches the oracle's.
        features, target, probabilities = _synthetic(60_000)
        coefficients, intercept = fit(features, target)
        fitted = log_loss(target, predict(features, coefficients, intercept))
        oracle = log_loss(target, probabilities)
        assert fitted <= oracle + 1e-3

    def test_handles_draw_targets(self):
        # The fitter accepts draws as fractional targets.
        features, _, _ = _synthetic(5_000)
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


def test_calibration_detects_overconfident_predictions():
    rng = np.random.default_rng(0)
    p = rng.uniform(0.05, 0.95, 200_000)
    y = (rng.uniform(size=p.size) < p).astype(float)
    bins = reliability(y, p)
    assert sum(count for _, _, count in bins) == p.size
    assert all(count > 0 for _, _, count in bins)
    assert max_calibration_error(bins) < 1.0
    assert max_calibration_error(reliability(y, np.clip(p + 0.2, 0, 1))) > 10.0


@pytest.fixture(scope="module")
def fitted_model():
    features, target, _ = _synthetic(20_000)
    return FittedWinProb(*fit(features, target))


class TestFittedWinProb:
    def test_predictions_are_monotone_probabilities(self, fitted_model):
        assert isinstance(fitted_model, WinProbModel)
        evaluations = [-10_000, *range(-1000, 1001, 50), 10_000]
        scores = [fitted_model.predict(cp) for cp in evaluations]
        assert scores == sorted(scores)
        assert all(0.0 <= score <= 1.0 for score in scores)

    def test_responds_to_clock(self, fitted_model):
        a = fitted_model.predict(-400, 1400, 1400, stm_clock=5.0, opp_clock=300.0)
        b = fitted_model.predict(-400, 1400, 1400, stm_clock=300.0, opp_clock=5.0)
        assert a != b

    def test_mate_flag_is_opt_in(self):
        rng = np.random.default_rng(1)
        model = FittedWinProb(rng.normal(0, 0.5, len(FEATURE_NAMES)), 0.0)
        lost = (-10000, 1002, 990, 12.0, 59.0)
        assert model.predict(*lost, is_mate=True) != model.predict(*lost, is_mate=False)
        ordinary = (-500, 1600, 1600, 60.0, 60.0)
        assert model.predict(*ordinary) == model.predict(*ordinary, is_mate=False)

    def test_missing_artifact_explains_how_to_regenerate(self, tmp_path):
        # What a fresh clone hits: data/ is gitignored, so there is no fitted model
        # until one is built. The error has to say so rather than surfacing a bare
        # FileNotFoundError from inside the JSON reader.
        with pytest.raises(FileNotFoundError, match="scripts/fit_winprob.py"):
            FittedWinProb.load(tmp_path / "absent.json")

    def test_round_trips_through_json(self, tmp_path):
        features, target, _ = _synthetic(5_000)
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


def _scramble_sample(feature_set, seed):
    """Mix nearly flat low-rated scrambles with games where evaluation matters."""
    rng = np.random.default_rng(seed)
    n = 40_000
    cp = rng.normal(0, 400, n)
    low = rng.uniform(size=n) < 0.5
    rating = np.where(low, rng.integers(600, 1000, n), rng.integers(1400, 2200, n))
    clock = np.where(low, rng.uniform(0.5, 8.0, n), rng.uniform(60.0, 600.0, n))
    controls = {}
    if feature_set == "v3":
        controls = dict(
            base_seconds=rng.choice([60, 180, 600], n), increment=rng.choice([0, 0, 2], n)
        )
    features = build_features(
        cp,
        rating,
        rating,
        clock,
        clock.copy(),
        np.zeros(n, dtype=bool),
        feature_set=feature_set,
        **controls,
    )
    slope = np.where(low, 0.02, 1.2)
    z = slope * np.clip(cp, -1000, 1000) / 100.0
    return features, (rng.uniform(size=n) < _sigmoid(z)).astype(float)


class TestMonotoneFit:
    @pytest.mark.parametrize(
        "feature_set, seed, ratings, clocks",
        [
            ("v2", 0, (800, 1600, 2800), (1.0, 15.0, 300.0)),
            ("v3", 12, (800, 1600, 2400), (1.0, 5.0, 60.0)),
        ],
    )
    def test_fit_never_inverts_in_scrambles(self, feature_set, seed, ratings, clocks):
        features, target = _scramble_sample(feature_set, seed)
        coefficients, intercept = fit_monotone(features, target, feature_set=feature_set)
        assert len(coefficients) == (16 if feature_set == "v3" else 14)

        cp = np.arange(-1000, 1001, 100)
        n = len(cp)
        controls = [{}]
        if feature_set == "v3":
            controls = [
                dict(base_seconds=np.full(n, base), increment=np.full(n, inc))
                for base, inc in product((0, 60, 600), (0, 2))
            ]
        for rating, clock, control in product(ratings, clocks, controls):
            grid = build_features(
                cp,
                np.full(n, rating),
                np.full(n, rating),
                np.full(n, clock),
                np.full(n, clock),
                np.zeros(n, dtype=bool),
                feature_set=feature_set,
                **control,
            )
            curve = predict(grid, coefficients, intercept)
            assert np.all(np.diff(curve) >= -1e-9), (rating, clock, control)

    def test_constrained_fit_still_allows_a_flat_curve(self):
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
            cps,
            np.full(2, 800),
            np.full(2, 800),
            np.full(2, 5.0),
            np.full(2, 5.0),
            np.zeros(2, dtype=bool),
        )
        curve = predict(flat, coefficients, intercept)
        # The score should barely change across twenty pawns in this sample.
        assert curve[1] - curve[0] < 0.35

    def test_is_deterministic(self):
        rng = np.random.default_rng(2)
        features = build_features(
            rng.normal(0, 300, 5_000),
            rng.integers(800, 2200, 5_000),
            rng.integers(800, 2200, 5_000),
            rng.uniform(1, 300, 5_000),
            rng.uniform(1, 300, 5_000),
            np.zeros(5_000, dtype=bool),
        )
        target = (rng.uniform(size=5_000) < 0.5).astype(float)
        a = fit_monotone(features, target)
        b = fit_monotone(features, target)
        assert np.array_equal(a[0], b[0])
        assert a[1] == b[1]

    def test_matches_unconstrained_when_no_constraint_binds(self):
        """With an easy, already-monotone problem the penalty must not distort the fit."""
        features, target, _ = _synthetic(20_000)
        plain = fit(features, target)
        constrained = fit_monotone(features, target)
        assert (
            log_loss(target, predict(features, *constrained))
            <= log_loss(target, predict(features, *plain)) + 5e-3
        )

    def test_accepts_a_zero_delta_external_feature(self):
        features, target, _ = _synthetic(5_000, seed=4)
        external = np.log1p(np.arange(len(features)) % 21)[:, None]
        base_constraints = monotone_constraint_rows()
        constraints = np.column_stack([base_constraints, np.zeros(len(base_constraints))])

        coefficients, _intercept = fit_monotone(
            np.column_stack([features, external]),
            target,
            constraint_rows=constraints,
        )

        assert len(coefficients) == len(FEATURE_NAMES) + 1

    def test_rejects_constraint_width_mismatch(self):
        features, target, _ = _synthetic(100, seed=5)
        with pytest.raises(ValueError, match="constraint columns"):
            fit_monotone(features, target, constraint_rows=np.zeros((2, 3)))
