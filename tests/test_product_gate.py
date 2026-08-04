"""The pre-registered product gate's decision logic — plan 013 §7.

These test the *judgement*, not the plumbing: whether a given set of numbers is a
pass or a fail. That is the part worth pinning, because criterion 4 says a failed
claim never ships, and a gate that mis-scores is worse than no gate at all — it
launders a failure into a pass.

The §3b reconstruction below is the anchor: the gate's classifier must reproduce
the published table from the same definitions, or it is measuring something else.
"""

from __future__ import annotations

import chess
import numpy as np
import pytest

from scripts.run_product_gate import (
    CALIBRATION_TOLERANCE_PP,
    DISAGREEMENT_PP,
    FIT_MONTH,
    MIN_GROUP_N,
    REQUIRED_THROW_RATIO,
    _fresh_month_or_die,
    check_calibration,
    check_disagreement,
    check_narrowness,
    classify_position,
)
from swindlefish.engines.stockfish import Score


def rows(k_and_threw: list[tuple[int, bool]]) -> list[dict]:
    return [{"fen": str(i), "k": k, "threw": t} for i, (k, t) in enumerate(k_and_threw)]


def group(k: int, n: int, throw_rate: float) -> list[tuple[int, bool]]:
    """`n` positions at narrowness `k`, of which `throw_rate` threw the win."""
    threw = round(n * throw_rate)
    return [(k, True)] * threw + [(k, False)] * (n - threw)


class TestFreshMonthGuard:
    def test_refuses_the_month_the_fit_consumed(self):
        # A gate run against training data looks like a pass and means nothing.
        with pytest.raises(SystemExit, match=FIT_MONTH):
            _fresh_month_or_die(
                f"https://database.lichess.org/standard/"
                f"lichess_db_standard_rated_{FIT_MONTH}.pgn.zst"
            )

    def test_allows_a_later_month(self):
        _fresh_month_or_die(
            "https://database.lichess.org/standard/lichess_db_standard_rated_2025-03.pgn.zst"
        )


class TestCriterion1Calibration:
    def test_passes_when_predictions_match_outcomes(self):
        rng = np.random.default_rng(0)
        predicted = rng.uniform(0.05, 0.95, size=20_000)
        # Outcomes drawn from the predictions themselves: perfectly calibrated.
        actual = (rng.uniform(size=20_000) < predicted).astype(float)
        result = check_calibration(predicted, actual)
        assert result.passed
        assert result.stats["max_calibration_error_pp"] <= CALIBRATION_TOLERANCE_PP

    def test_fails_when_the_curve_is_systematically_overconfident(self):
        rng = np.random.default_rng(1)
        predicted = rng.uniform(0.05, 0.95, size=20_000)
        # Outcomes 15pp below what was promised, everywhere.
        actual = (rng.uniform(size=20_000) < np.clip(predicted - 0.15, 0, 1)).astype(float)
        result = check_calibration(predicted, actual)
        assert not result.passed
        assert result.stats["max_calibration_error_pp"] > CALIBRATION_TOLERANCE_PP

    def test_fails_just_outside_the_bar(self):
        # A uniform 4pp offset: past the 3pp bar, and nowhere near catastrophic.
        # The gate must fail this rather than call it close enough.
        predicted = np.full(10_000, 0.50)
        actual = np.concatenate([np.ones(4_600), np.zeros(5_400)])
        result = check_calibration(predicted, actual)
        assert not result.passed


class TestCriterion2Disagreement:
    def test_passes_only_when_fitted_wins_in_the_region(self):
        # Fitted is right, Lichess is wrong, and they differ by well over 10pp.
        actual = np.array([1.0, 1.0, 0.0, 0.0] * 50)
        fitted = np.where(actual == 1.0, 0.90, 0.10)
        lichess = np.where(actual == 1.0, 0.40, 0.60)
        result = check_disagreement(fitted, lichess, actual)
        assert result.passed
        assert result.stats["fitted_log_loss"] < result.stats["lichess_log_loss"]

    def test_fails_when_lichess_is_the_better_curve_there(self):
        actual = np.array([1.0, 1.0, 0.0, 0.0] * 50)
        fitted = np.where(actual == 1.0, 0.40, 0.60)
        lichess = np.where(actual == 1.0, 0.90, 0.10)
        result = check_disagreement(fitted, lichess, actual)
        assert not result.passed

    def test_fails_when_nothing_disagrees(self):
        # No disagreement region means the product's central claim is untestable
        # on this month — that is a fail, not a vacuous pass.
        actual = np.array([1.0, 0.0] * 100)
        curve = np.where(actual == 1.0, 0.80, 0.20)
        result = check_disagreement(curve, curve.copy(), actual)
        assert not result.passed
        assert result.stats["n_region"] == 0

    def test_region_uses_the_pre_registered_threshold(self):
        # 9pp apart everywhere: below the bar, so nothing is in the region.
        actual = np.array([1.0, 0.0] * 100)
        fitted = np.full(200, 0.50)
        lichess = np.full(200, 0.50 - (DISAGREEMENT_PP - 1) / 100)
        assert check_disagreement(fitted, lichess, actual).stats["n_region"] == 0
        # 11pp apart: in the region.
        lichess = np.full(200, 0.50 - (DISAGREEMENT_PP + 1) / 100)
        assert check_disagreement(fitted, lichess, actual).stats["n_region"] == 200


class TestCriterion3Narrowness:
    def test_passes_at_the_gradient_3b_measured(self):
        # §3b: 28.4% at k=1 against 1.4% at k>=12 — about 20x.
        data = group(1, 400, 0.284) + group(12, 400, 0.014)
        result = check_narrowness(rows(data))
        assert result.passed
        assert result.stats["ratio"] > REQUIRED_THROW_RATIO

    def test_fails_a_flat_gradient(self):
        data = group(1, 400, 0.10) + group(12, 400, 0.09)
        assert not check_narrowness(rows(data)).passed

    def test_fails_an_underpowered_group_even_with_a_huge_ratio(self):
        # The n>=300 floor is pre-registered. A 20x ratio on 50 positions is not
        # a pass, and this is exactly the shape a tempting near-miss would take.
        data = group(1, 50, 0.40) + group(12, 400, 0.02)
        result = check_narrowness(rows(data))
        assert not result.passed
        assert result.stats["n_narrow"] < MIN_GROUP_N

    def test_zero_throws_in_the_wide_group_clears_unboundedly(self):
        # §3b's own wide tercile threw zero. That is a pass, not a divide-by-zero.
        data = group(1, 400, 0.25) + group(12, 400, 0.0)
        result = check_narrowness(rows(data))
        assert result.passed

    def test_fails_just_under_the_required_ratio(self):
        data = group(1, 400, 0.040) + group(12, 400, 0.010)  # exactly 4x
        assert not check_narrowness(rows(data)).passed

    def test_middle_k_values_are_excluded_from_both_groups(self):
        # 4 <= k <= 11 belongs to neither group; including it either way would
        # change the measured contrast.
        data = group(1, 400, 0.30) + group(7, 999, 1.0) + group(12, 400, 0.01)
        result = check_narrowness(rows(data))
        assert result.stats["n_narrow"] == 400
        assert result.stats["n_wide"] == 400


class TestPositionClassifier:
    """The §3b definitions, which decide what criterion 3 is even counting."""

    @staticmethod
    def board_and_moves(n: int):
        board = chess.Board()
        moves = list(board.legal_moves)[:n]
        return board, moves

    def test_counts_only_candidates_at_or_above_the_hold_threshold(self):
        board, moves = self.board_and_moves(4)
        candidates = [
            (moves[0], Score.from_cp(600)),
            (moves[1], Score.from_cp(200)),
            (moves[2], Score.from_cp(149)),  # just below: does not preserve
            (moves[3], Score.from_cp(-50)),
        ]
        k, threw = classify_position(board, moves[0], candidates)
        assert k == 2
        assert threw is False

    def test_ignores_positions_that_are_not_winning(self):
        board, moves = self.board_and_moves(2)
        candidates = [(moves[0], Score.from_cp(299)), (moves[1], Score.from_cp(10))]
        assert classify_position(board, moves[0], candidates) is None

    def test_played_move_below_the_threshold_is_a_throw(self):
        board, moves = self.board_and_moves(3)
        candidates = [
            (moves[0], Score.from_cp(500)),
            (moves[1], Score.from_cp(400)),
            (moves[2], Score.from_cp(20)),
        ]
        _, threw = classify_position(board, moves[2], candidates)
        assert threw is True

    def test_absent_move_is_thrown_only_when_the_list_bottoms_out(self):
        board, moves = self.board_and_moves(4)
        # Last candidate is below +150, so anything outside the list is worse.
        candidates = [
            (moves[0], Score.from_cp(500)),
            (moves[1], Score.from_cp(400)),
            (moves[2], Score.from_cp(100)),
        ]
        k, threw = classify_position(board, moves[3], candidates)
        assert threw is True
        assert k == 2

    def test_absent_move_is_excluded_when_every_candidate_still_wins(self):
        # The played move sits somewhere below the last candidate but may still
        # be winning — unknowable, so §3b excluded these (104 of 2,336 rows).
        board, moves = self.board_and_moves(4)
        candidates = [
            (moves[0], Score.from_cp(500)),
            (moves[1], Score.from_cp(400)),
            (moves[2], Score.from_cp(300)),
        ]
        assert classify_position(board, moves[3], candidates) is None

    def test_mate_scores_count_as_winning_and_preserving(self):
        board, moves = self.board_and_moves(2)
        candidates = [(moves[0], Score.from_mate(3)), (moves[1], Score.from_cp(-20))]
        k, threw = classify_position(board, moves[0], candidates)
        assert k == 1
        assert threw is False

    def test_empty_candidate_list_is_unusable(self):
        board, _ = self.board_and_moves(1)
        assert classify_position(board, chess.Move.from_uci("e2e4"), []) is None
