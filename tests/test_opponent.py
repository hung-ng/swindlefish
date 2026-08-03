"""Tests for swappable opponent move-distribution models."""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import chess
import pytest

from swindlefish.engines.maia import DEFAULT_WEIGHTS_DIR
from swindlefish.engines.stockfish import Score
from swindlefish.opponent import (
    MaiaOpponent,
    OpponentModel,
    StockfishNoise,
    TemptedNoise,
    softmax_over_losses,
    temperature,
)

needs_maia = pytest.mark.skipif(
    shutil.which("lc0") is None
    or not (Path(DEFAULT_WEIGHTS_DIR) / "maia-1500.pb.gz").exists(),
    reason="requires lc0 on PATH and Maia weights",
)


def test_implementations_satisfy_protocol_without_spawning_engines():
    assert isinstance(MaiaOpponent(), OpponentModel)
    assert isinstance(StockfishNoise.__new__(StockfishNoise), OpponentModel)
    assert isinstance(TemptedNoise.__new__(TemptedNoise), OpponentModel)


@needs_maia
def test_maia_returns_a_top_k_legal_distribution():
    model = MaiaOpponent()
    try:
        replies = model.replies(chess.Board(), rating=1500, clock=300.0, top_k=3)
    finally:
        model.close()
    assert 0 < len(replies) <= 3
    assert sum(replies.values()) == pytest.approx(1.0, abs=1e-6)
    assert all(move in chess.Board().legal_moves for move in replies)


class _ScriptedEngine:
    """Stockfish stand-in: a fixed candidate list plus per-FEN leaf evaluations."""

    def __init__(self, candidates, evaluations=None, default=0):
        self.scripted = candidates
        self.evaluations = evaluations or {}
        self.default = default
        self.evaluate_calls = []

    def candidates(self, board, multipv=5, depth=12):
        del board, depth
        return self.scripted[:multipv]

    def evaluate(self, board, depth=12):
        del depth
        self.evaluate_calls.append(board.fen())
        return Score.from_cp(self.evaluations.get(board.fen(), self.default))


# 28 legal moves, of which `f3e5` and `e4d5` are captures and `f1b5` a check.
TEMPTING_FEN = "rnbqkbnr/ppp2ppp/8/3pp3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3"


class TestTemptedNoise:
    """ADR 014: the trap move is absent from the multipv support at any temperature.

    `StockfishNoise` draws its support from `candidates(multipv=top_k)`, ranked by
    objective quality. A trap works precisely because the tempting move is objectively
    bad, so it falls outside the support and no amount of flattening can give it
    weight. `TemptedNoise` widens the support to the union with captures and checks,
    and credits each with `temptation_cp` before the softmax.
    """

    def _model(self, engine, **kwargs):
        return TemptedNoise(engine=engine, **kwargs)

    def _quiet_engine(self, evaluations=None):
        """Two quiet engine candidates; every capture and check is left to the union."""
        return _ScriptedEngine(
            [
                (chess.Move.from_uci("d2d4"), Score.from_cp(50)),
                (chess.Move.from_uci("b1c3"), Score.from_cp(30)),
            ],
            evaluations=evaluations,
        )

    def test_captures_and_checks_missing_from_multipv_enter_the_support(self):
        """The whole point: a move the engine ranked out still gets probability."""
        board = chess.Board(TEMPTING_FEN)
        engine = self._quiet_engine()
        replies = self._model(engine).replies(board, rating=1500, clock=300.0, top_k=2)

        assert chess.Move.from_uci("f3e5") in replies  # capture
        assert chess.Move.from_uci("e4d5") in replies  # capture
        assert chess.Move.from_uci("f1b5") in replies  # check
        # The engine's own candidates are kept, not displaced.
        assert chess.Move.from_uci("d2d4") in replies
        assert sum(replies.values()) == pytest.approx(1.0)

    def test_quiet_moves_outside_the_multipv_stay_out(self):
        """The support widens to tempting moves only, not to every legal move."""
        board = chess.Board(TEMPTING_FEN)
        replies = self._model(self._quiet_engine()).replies(
            board, rating=1500, clock=300.0, top_k=2
        )
        assert chess.Move.from_uci("a2a3") not in replies
        # Two engine candidates, two captures, one check.
        assert len(replies) == 5

    def test_the_added_moves_are_evaluated_from_the_replier_s_point_of_view(self):
        """A move is evaluated after being pushed, so the score must be negated back.

        Without the negation the sign flips and the worst tempting move would look
        like the best one.
        """
        board = chess.Board(TEMPTING_FEN)
        after_capture = board.copy(stack=False)
        after_capture.push_uci("f3e5")
        losing_capture = board.copy(stack=False)
        losing_capture.push_uci("e4d5")
        # Read with us to move: +900 for us means -900 for the replier, so `f3e5` is
        # the objectively worse of the two captures despite the larger raw number.
        engine = self._quiet_engine(
            evaluations={after_capture.fen(): 900, losing_capture.fen(): -100}
        )
        replies = self._model(engine).replies(board, rating=1500, clock=300.0, top_k=2)
        assert replies[chess.Move.from_uci("e4d5")] > replies[chess.Move.from_uci("f3e5")]

    def test_the_bonus_lifts_a_tempting_move_above_an_equal_quiet_one(self):
        """`temptation_cp` is what makes "looks good, is bad" representable."""
        board = chess.Board(TEMPTING_FEN)
        after = board.copy(stack=False)
        after.push_uci("f3e5")
        # The capture is worth exactly as much as the engine's best quiet move (50cp
        # from our side is -50 from the replier's, matching `d2d4`'s 50 loss of 0).
        engine = _ScriptedEngine(
            [(chess.Move.from_uci("d2d4"), Score.from_cp(50))],
            evaluations={after.fen(): -50},
        )
        replies = self._model(engine, temptation_cp=200.0).replies(
            board, rating=1500, clock=300.0, top_k=1
        )
        assert replies[chess.Move.from_uci("f3e5")] > replies[chess.Move.from_uci("d2d4")]

        # With no bonus the two are indistinguishable, which is the state ADR 014
        # found: equal loss, equal weight, and the trap never favoured.
        neutral = self._model(
            self._quiet_engine(evaluations={after.fen(): -50}), temptation_cp=0.0
        ).replies(board, rating=1500, clock=300.0, top_k=1)
        assert neutral[chess.Move.from_uci("f3e5")] == pytest.approx(
            neutral[chess.Move.from_uci("d2d4")]
        )

    def test_the_bonus_does_not_reward_a_move_for_having_been_missing(self):
        """Applied to every tempting move, so it cancels within that group.

        A bonus credited only to the *added* moves would be a bonus for absence from
        the multipv list rather than for temptation, and would rank a worse capture
        above a better one purely because the engine happened to list the better one.
        """
        board = chess.Board(TEMPTING_FEN)
        added = board.copy(stack=False)
        added.push_uci("e4d5")
        engine = _ScriptedEngine(
            # `f3e5` is a capture the engine listed; `e4d5` is a capture it did not.
            # Stored with us to move, so -10 negates to +10 for the replier, making
            # `e4d5` the worse of the two captures by 40cp.
            [(chess.Move.from_uci("f3e5"), Score.from_cp(50))],
            evaluations={added.fen(): -10},
        )
        replies = self._model(engine).replies(board, rating=1500, clock=300.0, top_k=1)
        assert replies[chess.Move.from_uci("f3e5")] > replies[chess.Move.from_uci("e4d5")]

    def test_moves_already_in_the_multipv_are_not_re_evaluated(self):
        """The added moves cost a search each; the engine's own already have scores."""
        board = chess.Board(TEMPTING_FEN)
        engine = _ScriptedEngine(
            [
                (chess.Move.from_uci("f3e5"), Score.from_cp(50)),
                (chess.Move.from_uci("e4d5"), Score.from_cp(10)),
                (chess.Move.from_uci("f1b5"), Score.from_cp(20)),
            ]
        )
        self._model(engine).replies(board, rating=1500, clock=300.0, top_k=3)
        # Every tempting move was already scored, so nothing needed a fresh search.
        assert engine.evaluate_calls == []

    def test_degenerate_inputs_match_stockfish_noise(self):
        engine = self._quiet_engine()
        model = self._model(engine)
        assert model.replies(chess.Board(), rating=1500, clock=300.0, top_k=0) == {}
        empty = self._model(_ScriptedEngine([]))
        assert empty.replies(chess.Board(), rating=1500, clock=300.0, top_k=5) == {}


class TestTemperature:
    def test_weaker_players_are_noisier(self):
        weak = temperature(1000, clock=300.0, base_seconds=300.0, increment=0.0)
        strong = temperature(2200, clock=300.0, base_seconds=300.0, increment=0.0)
        assert weak > strong

    def test_time_pressure_increases_noise(self):
        calm = temperature(1500, clock=300.0, base_seconds=300.0, increment=0.0)
        scramble = temperature(1500, clock=5.0, base_seconds=300.0, increment=0.0)
        assert scramble > calm

    def test_increment_softens_time_pressure(self):
        without = temperature(1500, clock=20.0, base_seconds=60.0, increment=0.0)
        with_increment = temperature(1500, clock=20.0, base_seconds=60.0, increment=1.0)
        assert with_increment < without

    def test_always_positive(self):
        assert temperature(3000, clock=0.0, base_seconds=60.0, increment=0.0) > 0

    def test_finite_at_zero_clock(self):
        # The scramble factor is reciprocal in remaining time resource, so without
        # SCRAMBLE_FLOOR this would diverge and the softmax would be undefined.
        assert math.isfinite(
            temperature(1500, clock=0.0, base_seconds=60.0, increment=0.0)
        )

    def test_bullet_and_blitz_scrambles_are_distinguishable(self):
        """The Plan 003 defect: a bounded scramble factor collapsed these together.

        Twenty seconds of a 5+0 game and five seconds of a 1+0 game are four times
        apart in real urgency. Under the old linear form they differed by 1%
        (226.8 vs 224.4), because both had already saturated the `1 + gain` ceiling.
        """
        blitz = temperature(1500, clock=20.0, base_seconds=300.0, increment=0.0)
        bullet = temperature(1500, clock=5.0, base_seconds=60.0, increment=0.0)
        assert abs(blitz - bullet) / min(blitz, bullet) > 0.10

    def test_deeper_scrambles_keep_separating(self):
        # Unlike the bounded form, the response does not flatten near zero clock.
        mild = temperature(1500, clock=20.0, base_seconds=60.0, increment=0.0)
        severe = temperature(1500, clock=5.0, base_seconds=60.0, increment=0.0)
        dire = temperature(1500, clock=1.0, base_seconds=60.0, increment=0.0)
        assert mild < severe < dire

    def test_fitted_parameters_override_the_hand_set_defaults(self):
        default = temperature(1500, clock=10.0, base_seconds=60.0, increment=0.0)
        gentler = temperature(
            1500, clock=10.0, base_seconds=60.0, increment=0.0, scramble_gain=0.1
        )
        assert gentler < default


class TestSoftmaxOverLosses:
    def test_lower_loss_gets_higher_probability(self):
        distribution = softmax_over_losses({"a": 0, "b": 300}, temperature=100.0)
        assert distribution["a"] > distribution["b"]

    def test_sums_to_one(self):
        distribution = softmax_over_losses(
            {"a": 0, "b": 150, "c": 400}, temperature=120.0
        )
        assert sum(distribution.values()) == pytest.approx(1.0)

    def test_high_temperature_flattens(self):
        sharp = softmax_over_losses({"a": 0, "b": 300}, temperature=30.0)
        flat = softmax_over_losses({"a": 0, "b": 300}, temperature=1000.0)
        assert flat["b"] > sharp["b"]

    def test_degenerate_inputs(self):
        assert softmax_over_losses({"only": 0}, temperature=100.0) == {"only": 1.0}
        assert softmax_over_losses({}, temperature=100.0) == {}
