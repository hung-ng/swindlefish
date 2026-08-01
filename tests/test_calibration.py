"""Tests for Test 0 calibration and the temperature fit's likelihood."""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

_SCRIPTS = Path(__file__).parent.parent / "scripts"
sys.path.insert(0, str(_SCRIPTS))


def _load(name):
    spec = importlib.util.spec_from_file_location(name, _SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fit_temperature = _load("fit_temperature")
calibrate_replies = _load("calibrate_replies")


def _row(losses, played_index, **overrides):
    row = {
        "losses": losses,
        "played_index": played_index,
        "rating": 1500,
        "clock": 300.0,
        "base_seconds": 300.0,
        "increment": 0.0,
        "game_id": 1,
        "clock_bucket": ">5m",
    }
    row.update(overrides)
    return row


class TestLogLikelihood:
    def test_is_a_mean_log_probability_and_therefore_negative(self):
        rows = [_row([0.0, 100.0, 200.0], 0)]
        value = fit_temperature.log_likelihood(rows, 90.0, 0.0, 0.0)
        assert -math.inf < value < 0.0

    def test_prefers_the_temperature_that_explains_the_played_move(self):
        # The human played the third-best move. A sharp model calls that unlikely;
        # a flatter one explains it better.
        rows = [_row([0.0, 150.0, 300.0], 2)]
        sharp = fit_temperature.log_likelihood(rows, 20.0, 0.0, 0.0)
        flat = fit_temperature.log_likelihood(rows, 300.0, 0.0, 0.0)
        assert flat > sharp

    def test_out_of_set_moves_are_floored_not_infinite(self):
        # Dropping these rows would keep only positions the model already explains.
        rows = [_row([0.0, 100.0], None)]
        value = fit_temperature.log_likelihood(rows, 90.0, 0.0, 0.0)
        assert value == pytest.approx(math.log(fit_temperature.OUT_OF_SET_FLOOR))

    def test_empty_input_is_negative_infinity(self):
        assert fit_temperature.log_likelihood([], 90.0, 0.0, 0.0) == -math.inf


class TestSplitByGame:
    def test_no_game_appears_on_both_sides(self):
        rows = [_row([0.0], 0, game_id=game) for game in range(10) for _ in range(3)]
        train, test = fit_temperature.split_by_game(rows, holdout=0.3)
        train_games = {row["game_id"] for row in train}
        test_games = {row["game_id"] for row in test}
        assert train_games & test_games == set()
        assert train_games | test_games == set(range(10))

    def test_splits_roughly_at_the_requested_fraction(self):
        rows = [_row([0.0], 0, game_id=game) for game in range(100)]
        _, test = fit_temperature.split_by_game(rows, holdout=0.3)
        assert 25 <= len({row["game_id"] for row in test}) <= 35


class TestBucketIndex:
    @pytest.mark.parametrize(
        ("probability", "expected_low"),
        [(0.0, 0.0), (0.03, 0.02), (0.15, 0.10), (0.99, 0.70), (1.0, 0.70)],
    )
    def test_lands_in_the_containing_bucket(self, probability, expected_low):
        index = calibrate_replies.bucket_index(probability)
        assert calibrate_replies.BUCKETS[index] == expected_low


class TestCalibrate:
    PARAMS = {"base_cp": 90.0, "rating_slope": 0.0, "scramble_gain": 0.0}

    def test_a_perfectly_predicted_move_shows_no_gap_in_its_bucket(self):
        # One legal reply: the model must assign it 1.0, and it was played.
        rows = [_row([0.0], 0)]
        result = calibrate_replies.calibrate(rows, self.PARAMS)
        top = result["buckets"][-1]
        assert top["predicted"] == pytest.approx(1.0)
        assert top["observed"] == pytest.approx(1.0)
        assert result["expected_calibration_error"] == pytest.approx(0.0)

    def test_error_is_large_when_confident_predictions_are_never_played(self):
        # The model is confident about move 0 every time; the human always plays 1.
        rows = [_row([0.0, 400.0], 1) for _ in range(20)]
        result = calibrate_replies.calibrate(rows, self.PARAMS)
        assert result["expected_calibration_error"] > 0.3

    def test_counts_every_modelled_reply_not_only_the_played_one(self):
        # Three replies per position over two positions is six predictions; a
        # model claiming 0.6 for a move nobody plays is miscalibrated too.
        rows = [_row([0.0, 100.0, 200.0], 0) for _ in range(2)]
        assert calibrate_replies.calibrate(rows, self.PARAMS)["n"] == 6

    def test_empty_input_reports_no_predictions(self):
        result = calibrate_replies.calibrate([], self.PARAMS)
        assert result["n"] == 0
        assert result["buckets"] == []
