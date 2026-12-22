"""Tests for swappable opponent move-distribution models."""

from __future__ import annotations

import math
import shutil
from pathlib import Path

import chess
import pytest
from scripted_engine import ScriptedEngine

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
    shutil.which("lc0") is None or not (Path(DEFAULT_WEIGHTS_DIR) / "maia-1500.pb.gz").exists(),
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


# Two captures (Nxe5 and exd5) and one check (Bb5+) among 28 legal moves.
TEMPTING_FEN = "rnbqkbnr/ppp2ppp/8/3pp3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 3"


def _after(uci):
    board = chess.Board(TEMPTING_FEN)
    board.push_uci(uci)
    return board.fen()


def _quiet_engine(scores=None):
    return ScriptedEngine(
        candidates=[
            (chess.Move.from_uci("d2d4"), Score.from_cp(50)),
            (chess.Move.from_uci("b1c3"), Score.from_cp(30)),
        ],
        scores=scores,
    )


def _replies(engine, top_k=2, **options):
    model = TemptedNoise(engine=engine, **options)
    return model.replies(chess.Board(TEMPTING_FEN), rating=1500, clock=300.0, top_k=top_k)


class TestTemptedNoise:
    def test_support_adds_only_captures_and_checks_to_engine_candidates(self):
        replies = _replies(_quiet_engine())
        assert {move.uci() for move in replies} == {"d2d4", "b1c3", "f3e5", "e4d5", "f1b5"}
        assert sum(replies.values()) == pytest.approx(1.0)

    def test_added_moves_are_evaluated_from_the_repliers_point_of_view(self):
        # Black is on move after either capture, so +900 is worse for White.
        engine = _quiet_engine({_after("f3e5"): 900, _after("e4d5"): -100})
        replies = _replies(engine)
        assert replies[chess.Move.from_uci("e4d5")] > replies[chess.Move.from_uci("f3e5")]

    def test_the_bonus_lifts_a_capture_above_an_equal_quiet_move(self):
        # Both moves are worth +50 for White before the bonus.
        engine = _quiet_engine({_after("f3e5"): -50})
        capture = chess.Move.from_uci("f3e5")
        quiet = chess.Move.from_uci("d2d4")
        neutral = _replies(engine, top_k=1, temptation_cp=0.0)
        boosted = _replies(engine, top_k=1, temptation_cp=200.0)
        assert neutral[capture] == pytest.approx(neutral[quiet])
        assert boosted[capture] > boosted[quiet]

    def test_the_bonus_preserves_the_order_of_listed_and_added_captures(self):
        listed = chess.Move.from_uci("f3e5")
        added = chess.Move.from_uci("e4d5")
        engine = ScriptedEngine(
            candidates=[(listed, Score.from_cp(50))],
            scores={_after("e4d5"): -10},
        )
        replies = _replies(engine, top_k=1)
        assert replies[listed] > replies[added]

    def test_moves_already_in_the_multipv_are_not_re_evaluated(self):
        engine = ScriptedEngine(
            candidates=[
                (chess.Move.from_uci("f3e5"), Score.from_cp(50)),
                (chess.Move.from_uci("e4d5"), Score.from_cp(10)),
                (chess.Move.from_uci("f1b5"), Score.from_cp(20)),
            ]
        )
        _replies(engine, top_k=3)
        assert engine.evaluated_fens == []

    def test_empty_candidates_or_zero_width_give_no_replies(self):
        model = TemptedNoise(engine=_quiet_engine())
        assert model.replies(chess.Board(), rating=1500, clock=300.0, top_k=0) == {}
        empty = TemptedNoise(engine=ScriptedEngine(candidates=[]))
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
        assert math.isfinite(temperature(1500, clock=0.0, base_seconds=60.0, increment=0.0))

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
        gentler = temperature(1500, clock=10.0, base_seconds=60.0, increment=0.0, scramble_gain=0.1)
        assert gentler < default


class TestSoftmaxOverLosses:
    def test_lower_loss_gets_higher_probability(self):
        distribution = softmax_over_losses({"a": 0, "b": 300}, temperature=100.0)
        assert distribution["a"] > distribution["b"]

    def test_sums_to_one(self):
        distribution = softmax_over_losses({"a": 0, "b": 150, "c": 400}, temperature=120.0)
        assert sum(distribution.values()) == pytest.approx(1.0)

    def test_high_temperature_flattens(self):
        sharp = softmax_over_losses({"a": 0, "b": 300}, temperature=30.0)
        flat = softmax_over_losses({"a": 0, "b": 300}, temperature=1000.0)
        assert flat["b"] > sharp["b"]

    def test_degenerate_inputs(self):
        assert softmax_over_losses({"only": 0}, temperature=100.0) == {"only": 1.0}
        assert softmax_over_losses({}, temperature=100.0) == {}
