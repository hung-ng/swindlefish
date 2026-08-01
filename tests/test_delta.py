"""Tests for practical uplift and the increment-aware clock measure."""

from __future__ import annotations

import chess
import pytest

from swindlefish.delta import delta, pressure
from swindlefish.engines.stockfish import Score
from swindlefish.scoring import MoveScore


class TestPressure:
    def test_full_clock_is_one(self):
        assert pressure(60.0, base_seconds=60.0, increment=0.0) == pytest.approx(1.0)

    def test_half_clock_is_half(self):
        assert pressure(30.0, base_seconds=60.0, increment=0.0) == pytest.approx(0.5)

    def test_increment_makes_the_same_clock_more_comfortable(self):
        without = pressure(20.0, base_seconds=60.0, increment=0.0)
        with_increment = pressure(20.0, base_seconds=60.0, increment=1.0)
        assert with_increment > without

    def test_full_clock_with_increment_is_one(self):
        assert pressure(60.0, base_seconds=60.0, increment=1.0) == pytest.approx(1.0)

    def test_zero_base_without_increment_is_zero(self):
        assert pressure(100.0, base_seconds=0.0, increment=0.0) == 0.0

    def test_nonpositive_clock_is_flagged(self):
        assert pressure(0.0, base_seconds=60.0, increment=1.0) == 0.0
        assert pressure(-2.0, base_seconds=60.0, increment=0.0) == 0.0


class TestDelta:
    def test_zero_when_engine_move_is_also_best_practically(self):
        e4 = chess.Move.from_uci("e2e4")
        ranked = [
            MoveScore(e4, 0.60, {}, 0.0, Score.from_cp(20)),
            MoveScore(chess.Move.from_uci("d2d4"), 0.40, {}, 0.0, Score.from_cp(10)),
        ]
        assert delta(ranked, engine_best=e4) == pytest.approx(0.0)

    def test_positive_uplift_when_practical_move_scores_better(self):
        engine_best = chess.Move.from_uci("e2e4")
        ranked = [
            MoveScore(
                chess.Move.from_uci("h2h4"), 0.31, {}, 0.20, Score.from_cp(-800)
            ),
            MoveScore(engine_best, 0.03, {}, 0.0, Score.from_cp(-620)),
        ]
        assert delta(ranked, engine_best) == pytest.approx(0.28)

    def test_empty_ranking_is_zero(self):
        assert delta([], chess.Move.from_uci("e2e4")) == 0.0

    def test_missing_engine_move_uses_conservative_worst_scored_move(self):
        ranked = [
            MoveScore(
                chess.Move.from_uci("h2h4"), 0.31, {}, 0.20, Score.from_cp(-800)
            ),
            MoveScore(
                chess.Move.from_uci("a2a4"), 0.10, {}, 0.0, Score.from_cp(-900)
            ),
        ]
        assert delta(ranked, chess.Move.from_uci("e2e4")) == pytest.approx(0.21)
