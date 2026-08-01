"""Opponent models that predict a distribution over human replies."""

from __future__ import annotations

import math
from collections.abc import Hashable
from typing import Protocol, TypeVar, runtime_checkable

import chess

from swindlefish.delta import pressure
from swindlefish.engines.maia import MaiaPool, nearest_maia_rating
from swindlefish.engines.stockfish import DEFAULT_DEPTH, StockfishEngine

# The opponent's reply support. A swindle is a move whose *natural human reply
# loses* — that reply is a blunder, and a blunder is not in Stockfish's top five.
# At top_k=5 all probability mass sits on near-best engine replies, so
# P(opponent falls for it) is zero by construction for every trap the project
# exists to find. The width is what lets `trap_value` be nonzero at all.
DEFAULT_TOP_K = 20

BASE_TEMPERATURE_CP = 90.0
RATING_PIVOT = 1600.0
RATING_SLOPE = 0.0005

# The scramble response is multiplicative in the *reciprocal* of remaining time
# resource rather than linear in it. A linear `1 + gain * (1 - resource)` is bounded
# above by `1 + gain` as the clock hits zero, so every severe scramble collapses onto
# the same temperature: Plan 003 measured 226.8 for 20s of a 5+0 game and 224.4 for
# 5s of a 1+0 game, a 4x difference in real urgency rendered as 1%. The reciprocal is
# unbounded, so "nearly flagging" stays distinguishable from "low but playable".
#
# SCRAMBLE_FLOOR keeps it finite at zero clock, which the fit and the engine both
# need — it caps the multiplier at 1/floor.
SCRAMBLE_GAIN = 1.5
SCRAMBLE_FLOOR = 0.02

K = TypeVar("K", bound=Hashable)


@runtime_checkable
class OpponentModel(Protocol):
    """Board and opponent context to probabilities over legal moves."""

    name: str

    def replies(
        self,
        board: chess.Board,
        rating: int,
        clock: float,
        top_k: int = DEFAULT_TOP_K,
    ) -> dict[chess.Move, float]: ...


class MaiaOpponent:
    """Maia's policy head, which models rating but has no clock axis."""

    name = "maia"

    def __init__(self, pool: MaiaPool | None = None) -> None:
        self._pool = pool or MaiaPool()
        self._owns_pool = pool is None

    def replies(
        self,
        board: chess.Board,
        rating: int,
        clock: float,
        top_k: int = DEFAULT_TOP_K,
    ) -> dict[chess.Move, float]:
        del clock
        if top_k <= 0:
            return {}
        raw = self._pool.policy(board, nearest_maia_rating(rating))
        top = sorted(raw.items(), key=lambda item: -item[1])[:top_k]
        total = sum(probability for _, probability in top)
        if total <= 0:
            return {}
        return {move: probability / total for move, probability in top}

    def close(self) -> None:
        if self._owns_pool:
            self._pool.close()


def temperature(
    rating: int,
    clock: float,
    base_seconds: float,
    increment: float,
    *,
    base_cp: float = BASE_TEMPERATURE_CP,
    rating_slope: float = RATING_SLOPE,
    scramble_gain: float = SCRAMBLE_GAIN,
) -> float:
    """Centipawn softmax temperature for a player's rating and clock.

    Parameters are injectable so `scripts/fit_temperature.py` can search over them
    without rebuilding the model; the defaults are the hand-set Plan 002 values.
    """
    rating_factor = max(0.3, 1.0 + rating_slope * (RATING_PIVOT - rating))
    # Still clamped at the top: more than a full allocation of time remaining does
    # not make a player sharper than comfortable. The bottom is a small positive
    # floor rather than zero, which is what keeps the reciprocal finite.
    clock_resource = min(1.0, max(SCRAMBLE_FLOOR, pressure(clock, base_seconds, increment)))
    scramble_factor = 1.0 + scramble_gain * (1.0 / clock_resource - 1.0)
    return base_cp * rating_factor * scramble_factor


def softmax_over_losses(losses: dict[K, float], temperature: float) -> dict[K, float]:
    """Convert centipawn losses into a stable Boltzmann distribution."""
    if not losses:
        return {}
    smallest = min(losses.values())
    scale = max(temperature, 1e-6)
    weights = {
        key: math.exp(-(loss - smallest) / scale) for key, loss in losses.items()
    }
    total = sum(weights.values())
    if total <= 0:
        return {}
    return {key: weight / total for key, weight in weights.items()}


class StockfishNoise:
    """Human-like errors approximated by temperature-scaled engine losses."""

    name = "stockfish-noise"

    def __init__(
        self,
        engine: StockfishEngine | None = None,
        base_seconds: float = 300.0,
        increment: float = 0.0,
        depth: int = DEFAULT_DEPTH,
        *,
        base_cp: float = BASE_TEMPERATURE_CP,
        rating_slope: float = RATING_SLOPE,
        scramble_gain: float = SCRAMBLE_GAIN,
    ) -> None:
        self._engine = engine or StockfishEngine()
        self._owns_engine = engine is None
        self.base_seconds = base_seconds
        self.increment = increment
        self.depth = depth
        # Defaults are the hand-set Plan 002 values; callers pass the fitted ones
        # from `data/temperature_fit.json` (ADR 006).
        self.base_cp = base_cp
        self.rating_slope = rating_slope
        self.scramble_gain = scramble_gain

    def replies(
        self,
        board: chess.Board,
        rating: int,
        clock: float,
        top_k: int = DEFAULT_TOP_K,
    ) -> dict[chess.Move, float]:
        if top_k <= 0:
            return {}
        candidates = self._engine.candidates(board, multipv=top_k, depth=self.depth)
        if not candidates:
            return {}
        best = candidates[0][1].scalar
        losses = {move: float(best - score.scalar) for move, score in candidates}
        return softmax_over_losses(
            losses,
            temperature(
                rating,
                clock,
                self.base_seconds,
                self.increment,
                base_cp=self.base_cp,
                rating_slope=self.rating_slope,
                scramble_gain=self.scramble_gain,
            ),
        )

    def close(self) -> None:
        if self._owns_engine:
            self._engine.close()
