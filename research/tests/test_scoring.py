"""Tests for practical expected-score calculation and move ranking."""

from __future__ import annotations

import chess
import pytest
from scripted_engine import ScriptedEngine

from swindlefish.engines.stockfish import Score
from swindlefish.scoring import GameContext, rank_moves, score_move
from swindlefish.validation import ScoringPosition, top_three_rates

CTX = GameContext(
    stm_rating=1500,
    opp_rating=1500,
    stm_clock=300.0,
    opp_clock=300.0,
    base_seconds=300.0,
    increment=0.0,
)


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


def _score(board, uci, engine, replies=None, **options):
    return score_move(
        board,
        chess.Move.from_uci(uci),
        CTX,
        engine=engine,
        opponent=FakeOpponent(replies),
        winprob=FakeWinProb(),
        **options,
    )


def test_score_is_probability_weighted_average():
    engine = ScriptedEngine(
        scores={
            _fen_after("e2e4", "e7e5"): 200,
            _fen_after("e2e4", "d7d5"): -200,
        }
    )
    result = _score(chess.Board(), "e2e4", engine, {"e7e5": 0.75, "d7d5": 0.25})
    assert result.practical_score == pytest.approx(0.55)
    assert result.trap_value == pytest.approx(0.20)
    assert sum(result.replies.values()) == pytest.approx(1.0)


def test_rank_moves_is_sorted_and_reuses_candidate_scores():
    e4 = chess.Move.from_uci("e2e4")
    d4 = chess.Move.from_uci("d2d4")
    engine = ScriptedEngine(candidates=[(e4, Score.from_cp(20)), (d4, Score.from_cp(10))])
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
    assert len(engine.evaluated_fens) == 2
    assert {item.engine_score for item in ranked} == {Score.from_cp(20), Score.from_cp(10)}


def test_reply_widths_and_temperatures_share_one_root_search():
    engine = ScriptedEngine()
    row = {
        "fen": chess.STARTING_FEN,
        "group": "escape",
        "played_uci": "g1f3",
        "stm_rating": 1500,
        "opp_rating": 1700,
        "stm_clock": 42,
        "opp_clock": 5,
        "base_seconds": 180,
        "increment": 2,
    }
    position = ScoringPosition(row, engine, FakeWinProb(), multipv=4, depth=3)
    narrow = position.rank(1)
    wide = position.rank(2, {"base_cp": 80.0})
    assert engine.candidate_calls == 1 + 2 * 4
    assert len(narrow) == len(wide) == 4
    assert all(len(move.replies) == 1 for move in narrow)
    assert all(len(move.replies) == 2 for move in wide)
    assert position.top_three(wide) == (True, True)
    assert top_three_rates([(True, False), (True, True)]) == (1, 0.5)
    assert top_three_rates([]) == (0, 0)


@pytest.mark.parametrize("search_depth", [1, 2])
def test_immediate_checkmate_scores_one_without_replies_or_traps(search_depth):
    board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
    result = _score(board, "f7g7", ScriptedEngine(), search_depth=search_depth)
    assert result.practical_score == 1.0
    assert result.replies == {}
    assert result.trap_value == result.trap_ev == result.trap_mass == 0.0


def test_no_opponent_distribution_falls_back_to_objective_score():
    result = _score(chess.Board(), "e2e4", ScriptedEngine(default=-200), replies={})
    assert result.practical_score == pytest.approx(0.6)
    assert result.replies == {}
    assert result.trap_value == result.trap_ev == result.trap_mass == 0.0


def test_rank_moves_on_checkmate_is_empty():
    board = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
    assert (
        rank_moves(
            board,
            CTX,
            engine=ScriptedEngine(),
            opponent=FakeOpponent(),
            winprob=FakeWinProb(),
        )
        == []
    )


def _score_replies(replies, *, knight_cp=400):
    # Only ...Nf6 changes the evaluation. At +400 it scores 0.7 for White.
    engine = ScriptedEngine(scores={_fen_after("e2e4", "g8f6"): knight_cp})
    return _score(chess.Board(), "e2e4", engine, replies)


def test_widening_reply_support_leaves_trap_value_flat():
    narrow = _score_replies({"e7e5": 0.6, "g8f6": 0.4}, knight_cp=-400)
    wide = _score_replies({"e7e5": 0.4, "d7d5": 0.35, "g8f6": 0.25}, knight_cp=-400)

    # ...Nf6 remains Black's best reply and ...e5 remains the most likely.
    knight = chess.Move.from_uci("g8f6")
    assert wide.replies[knight] < narrow.replies[knight]
    assert narrow.trap_value == pytest.approx(0.20)
    assert wide.trap_value == pytest.approx(0.20)


class TestProbabilityWeightedTrapMetrics:
    def test_trap_ev_is_practical_score_above_the_opponents_best_reply(self):
        result = _score_replies({"e7e5": 0.6, "g8f6": 0.4})
        assert result.trap_ev == pytest.approx(result.practical_score - 0.5)
        assert result.trap_ev == pytest.approx(0.08)

    def test_trap_ev_scales_with_the_probability_of_the_blunder(self):
        rarely = _score_replies({"e7e5": 0.9, "g8f6": 0.1})
        sometimes = _score_replies({"e7e5": 0.7, "g8f6": 0.3})
        often = _score_replies({"e7e5": 0.4, "g8f6": 0.6})
        assert rarely.trap_ev < sometimes.trap_ev < often.trap_ev

        # The old metric jumps when the blunder becomes the most likely reply.
        assert rarely.trap_value == pytest.approx(sometimes.trap_value)
        assert sometimes.trap_value == pytest.approx(0.0)
        assert often.trap_value == pytest.approx(0.2)

    def test_trap_mass_reports_the_share_of_replies_that_concede(self):
        result = _score_replies({"e7e5": 0.55, "d7d5": 0.2, "g8f6": 0.25})
        # Only ...Nf6 crosses the 0.10 threshold.
        assert result.trap_mass == pytest.approx(0.25)

    def test_trap_mass_ignores_replies_below_the_threshold(self):
        result = _score_replies({"e7e5": 0.5, "g8f6": 0.5}, knight_cp=100)
        assert result.trap_mass == pytest.approx(0.0)
        assert result.trap_ev > 0.0

    def test_no_trap_when_every_reply_is_equally_good(self):
        result = _score_replies({"e7e5": 0.5, "d7d5": 0.5})
        assert result.trap_ev == pytest.approx(0.0)
        assert result.trap_mass == pytest.approx(0.0)


class TestDepthTwoSearch:
    def _trap_engine(self):
        """After 1.e4 e5, 2.Nf3 turns a -400 position into +600. The d4 line stays equal."""
        bait_leaf = _fen_after("e2e4", "e7e5")
        sprung = _fen_after("e2e4", "e7e5", "g1f3")
        # Black is on move after Nf3, so the engine reports -600.
        engine = ScriptedEngine(
            scores={bait_leaf: -400, sprung: -600},
            candidates=[
                (chess.Move.from_uci("e2e4"), Score.from_cp(-400)),
                (chess.Move.from_uci("d2d4"), Score.from_cp(0)),
            ],
        )
        engine.follow_ups = {bait_leaf: chess.Move.from_uci("g1f3")}
        return engine

    def _ranked(self, search_depth):
        return rank_moves(
            chess.Board(),
            CTX,
            engine=self._trap_engine(),
            opponent=FakeOpponent({"e7e5": 1.0}),
            winprob=FakeWinProb(),
            multipv=2,
            top_k=1,
            search_depth=search_depth,
        )

    def test_follow_up_reverses_the_ranking_of_the_trap_and_quiet_move(self):
        shallow = self._ranked(search_depth=1)
        deep = self._ranked(search_depth=2)
        assert [item.move.uci() for item in shallow] == ["d2d4", "e2e4"]
        assert [item.move.uci() for item in deep] == ["e2e4", "d2d4"]
        assert shallow[1].practical_score == pytest.approx(0.3)
        assert deep[0].practical_score == pytest.approx(0.8)

    def test_a_declined_trap_does_not_score_as_one(self):
        engine = self._trap_engine()
        declined = _fen_after("e2e4", "d7d5")
        engine.scores[declined] = -400
        engine.follow_ups[declined] = chess.Move.from_uci("g1f3")
        engine.scores[_fen_after("e2e4", "d7d5", "g1f3")] = 400  # still bad for us
        result = _score(chess.Board(), "e2e4", engine, {"d7d5": 1.0}, search_depth=2)
        assert result.practical_score == pytest.approx(0.3)

    def test_mate_at_the_second_ply_scores_exactly_one(self):
        # After Kf7, Black must play Kh7 and White mates with Rh1.
        board = chess.Board("7k/8/6K1/8/8/8/8/R7 w - - 0 1")
        forced = board.copy()
        forced.push_uci("g6f7")
        forced.push_uci("h8h7")
        engine = ScriptedEngine()
        engine.follow_ups[forced.fen()] = chess.Move.from_uci("a1h1")

        shallow = _score(board, "g6f7", ScriptedEngine(), search_depth=1)
        deep = _score(board, "g6f7", engine, search_depth=2)
        assert shallow.practical_score == pytest.approx(0.5)
        assert deep.practical_score == 1.0

    def test_depth_one_is_the_default_and_costs_no_extra_searches(self):
        scores = {_fen_after("e2e4", "e7e5"): 200}
        replies = {"e7e5": 1.0}
        engine = ScriptedEngine(scores=scores)
        default = _score(chess.Board(), "e2e4", engine, replies)
        explicit = _score(
            chess.Board(), "e2e4", ScriptedEngine(scores=scores), replies, search_depth=1
        )
        assert default.practical_score == pytest.approx(explicit.practical_score)
        assert default.practical_score == pytest.approx(0.6)
        assert engine.candidate_calls == 0


def test_illegal_candidate_is_rejected():
    with pytest.raises(ValueError, match="illegal move"):
        _score(chess.Board(), "e2e5", ScriptedEngine())
