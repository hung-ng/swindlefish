"""Tests for practical expected-score calculation and move ranking."""

from __future__ import annotations

import chess
import pytest

from swindlefish.engines.stockfish import Score
from swindlefish.scoring import GameContext, rank_moves, score_move

CTX = GameContext(
    stm_rating=1500,
    opp_rating=1500,
    stm_clock=300.0,
    opp_clock=300.0,
    base_seconds=300.0,
    increment=0.0,
)


class FakeEngine:
    def __init__(self, scores=None, candidates=None, default=0):
        self.scores = scores or {}
        self.scripted_candidates = candidates
        self.default = default
        self.evaluate_calls = 0

    def evaluate(self, board, depth=12):
        del depth
        self.evaluate_calls += 1
        return Score.from_cp(self.scores.get(board.fen(), self.default))

    def candidates(self, board, multipv=5, depth=12):
        del depth
        if self.scripted_candidates is not None:
            return self.scripted_candidates[:multipv]
        return [(move, Score.from_cp(self.default)) for move in list(board.legal_moves)[:multipv]]


class FakeOpponent:
    name = "fake"

    def __init__(self, distribution=None):
        self.distribution = distribution

    def replies(self, board, rating, clock, top_k=5):
        del rating, clock
        if self.distribution is not None:
            legal = {
                chess.Move.from_uci(uci): probability
                for uci, probability in self.distribution.items()
                if chess.Move.from_uci(uci) in board.legal_moves
            }
            return dict(list(legal.items())[:top_k])
        moves = list(board.legal_moves)[:top_k]
        return {move: 1.0 / len(moves) for move in moves} if moves else {}


class FakeWinProb:
    name = "fake-winprob"

    def predict(
        self,
        eval_cp,
        stm_rating=1600,
        opp_rating=1600,
        stm_clock=300.0,
        opp_clock=300.0,
        ply=0,
        time_control="",
    ):
        del stm_rating, opp_rating, stm_clock, opp_clock, ply, time_control
        return max(0.0, min(1.0, 0.5 + eval_cp / 2000.0))


def _fen_after(*moves):
    board = chess.Board()
    for move in moves:
        board.push_uci(move)
    return board.fen()


def test_score_is_probability_weighted_average():
    engine = FakeEngine(
        scores={
            _fen_after("e2e4", "e7e5"): 200,
            _fen_after("e2e4", "d7d5"): -200,
        }
    )
    result = score_move(
        chess.Board(),
        chess.Move.from_uci("e2e4"),
        CTX,
        engine=engine,
        opponent=FakeOpponent({"e7e5": 0.75, "d7d5": 0.25}),
        winprob=FakeWinProb(),
    )
    assert result.practical_score == pytest.approx(0.55)
    assert result.trap_value == pytest.approx(0.20)
    assert sum(result.replies.values()) == pytest.approx(1.0)


def test_rank_moves_is_sorted_and_reuses_candidate_scores():
    e4 = chess.Move.from_uci("e2e4")
    d4 = chess.Move.from_uci("d2d4")
    engine = FakeEngine(candidates=[(e4, Score.from_cp(20)), (d4, Score.from_cp(10))])
    ranked = rank_moves(
        chess.Board(),
        CTX,
        engine=engine,
        opponent=FakeOpponent(),
        winprob=FakeWinProb(),
        multipv=2,
        top_k=1,
    )
    assert [item.practical_score for item in ranked] == sorted(
        [item.practical_score for item in ranked], reverse=True
    )
    assert engine.evaluate_calls == 2
    assert {item.engine_score for item in ranked} == {Score.from_cp(20), Score.from_cp(10)}


def test_terminal_checkmate_scores_exactly_one():
    board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
    result = score_move(
        board,
        chess.Move.from_uci("f7g7"),
        CTX,
        engine=FakeEngine(),
        opponent=FakeOpponent(),
        winprob=FakeWinProb(),
    )
    assert result.practical_score == 1.0
    assert result.replies == {}


def test_no_opponent_distribution_falls_back_to_objective_score():
    result = score_move(
        chess.Board(),
        chess.Move.from_uci("e2e4"),
        CTX,
        engine=FakeEngine(default=-200),
        opponent=FakeOpponent({}),
        winprob=FakeWinProb(),
    )
    assert result.practical_score == pytest.approx(0.6)


def test_rank_moves_on_checkmate_is_empty():
    board = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
    assert (
        rank_moves(
            board,
            CTX,
            engine=FakeEngine(),
            opponent=FakeOpponent(),
            winprob=FakeWinProb(),
        )
        == []
    )


def test_trap_value_is_diluted_rather_than_raised_by_a_wider_reply_set():
    """Plan 003 Phase 1's finding, pinned.

    `trap_value` is a *difference between two leaf scores*, so it is blind to how
    much probability the losing reply carries. Widening the reply support dilutes
    that probability without changing the difference, so the metric does not grow
    when a trap becomes more representable — it simply stops tracking it. This is
    why widening 5 to 20 left `trap_value` flat on real escapes, and it is a
    property of the metric's definition rather than of the opponent's support.
    """
    engine = FakeEngine(
        scores={
            _fen_after("e2e4", "e7e5"): 0,
            _fen_after("e2e4", "d7d5"): 0,
            _fen_after("e2e4", "g8f6"): -400,
        }
    )
    board = chess.Board()
    narrow = score_move(
        board,
        chess.Move.from_uci("e2e4"),
        CTX,
        engine=engine,
        opponent=FakeOpponent({"e7e5": 0.6, "g8f6": 0.4}),
        winprob=FakeWinProb(),
    )
    wide = score_move(
        board,
        chess.Move.from_uci("e2e4"),
        CTX,
        engine=engine,
        opponent=FakeOpponent({"e7e5": 0.4, "d7d5": 0.35, "g8f6": 0.25}),
        winprob=FakeWinProb(),
    )

    # The losing reply g8f6 is present in both sets and is equally punished, yet
    # the wider set reports no trap at all: the anchor reply is unchanged while
    # `best_for_opponent` shifts to an equally-good alternative.
    assert narrow.trap_value == pytest.approx(0.20)
    assert wide.trap_value == pytest.approx(0.20)
    assert wide.replies[chess.Move.from_uci("g8f6")] < narrow.replies[
        chess.Move.from_uci("g8f6")
    ]


class TestProbabilityWeightedTrapMetrics:
    """Plan 004's replacements for the probability-blind `trap_value`."""

    def _score(self, distribution):
        # Scores are from our point of view, so the opponent's *blunder* is the
        # reply that leaves us better off: g8f6 at +400 is worth 0.7 to us, while
        # the two sound replies hold us to 0.5.
        engine = FakeEngine(
            scores={
                _fen_after("e2e4", "e7e5"): 0,
                _fen_after("e2e4", "d7d5"): 0,
                _fen_after("e2e4", "g8f6"): 400,
            }
        )
        return score_move(
            chess.Board(),
            chess.Move.from_uci("e2e4"),
            CTX,
            engine=engine,
            opponent=FakeOpponent(distribution),
            winprob=FakeWinProb(),
        )

    def test_trap_ev_is_practical_score_above_the_opponents_best_reply(self):
        result = self._score({"e7e5": 0.6, "g8f6": 0.4})
        # Best reply for the opponent scores 0.5 for us; the blunder scores 0.7.
        assert result.trap_ev == pytest.approx(result.practical_score - 0.5)
        assert result.trap_ev == pytest.approx(0.08)

    def test_trap_ev_scales_with_the_probability_of_the_blunder(self):
        rarely = self._score({"e7e5": 0.9, "g8f6": 0.1})
        sometimes = self._score({"e7e5": 0.7, "g8f6": 0.3})
        often = self._score({"e7e5": 0.4, "g8f6": 0.6})
        assert rarely.trap_ev < sometimes.trap_ev < often.trap_ev

        # The defect this replaces: across the same three distributions —
        # identical replies, identical leaf scores, only the probability moving —
        # `trap_value` is a step function of which reply happens to be most
        # likely. It is flat while the blunder is a minority reply, then jumps
        # once it takes the lead.
        assert rarely.trap_value == pytest.approx(sometimes.trap_value)
        assert sometimes.trap_value == pytest.approx(0.0)
        assert often.trap_value == pytest.approx(0.2)

    def test_trap_mass_reports_the_share_of_replies_that_concede(self):
        result = self._score({"e7e5": 0.55, "d7d5": 0.2, "g8f6": 0.25})
        # Only g8f6 concedes >= the 0.10 threshold; the other two are equal-best.
        assert result.trap_mass == pytest.approx(0.25)

    def test_trap_mass_ignores_replies_below_the_threshold(self):
        engine = FakeEngine(
            scores={
                _fen_after("e2e4", "e7e5"): 0,
                _fen_after("e2e4", "g8f6"): 100,  # worth 0.05, under the threshold
            }
        )
        result = score_move(
            chess.Board(),
            chess.Move.from_uci("e2e4"),
            CTX,
            engine=engine,
            opponent=FakeOpponent({"e7e5": 0.5, "g8f6": 0.5}),
            winprob=FakeWinProb(),
        )
        assert result.trap_mass == pytest.approx(0.0)
        assert result.trap_ev > 0.0

    def test_no_trap_when_every_reply_is_equally_good(self):
        result = self._score({"e7e5": 0.5, "d7d5": 0.5})
        assert result.trap_ev == pytest.approx(0.0)
        assert result.trap_mass == pytest.approx(0.0)

    def test_terminal_and_empty_distributions_report_no_trap(self):
        board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
        mate = score_move(
            board,
            chess.Move.from_uci("f7g7"),
            CTX,
            engine=FakeEngine(),
            opponent=FakeOpponent(),
            winprob=FakeWinProb(),
        )
        assert mate.trap_ev == 0.0
        assert mate.trap_mass == 0.0


def test_illegal_candidate_is_rejected():
    with pytest.raises(ValueError, match="illegal move"):
        score_move(
            chess.Board(),
            chess.Move.from_uci("e2e5"),
            CTX,
            engine=FakeEngine(),
            opponent=FakeOpponent(),
            winprob=FakeWinProb(),
        )
