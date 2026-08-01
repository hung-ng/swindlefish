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
SCRAMBLE_GAIN = 1.5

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


def temperature(rating: int, clock: float, base_seconds: float, increment: float) -> float:
    """Centipawn softmax temperature for a player's rating and clock."""
    rating_factor = max(0.3, 1.0 + RATING_SLOPE * (RATING_PIVOT - rating))
    clock_resource = min(1.0, max(0.0, pressure(clock, base_seconds, increment)))
    scramble_factor = 1.0 + SCRAMBLE_GAIN * (1.0 - clock_resource)
    return BASE_TEMPERATURE_CP * rating_factor * scramble_factor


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
    ) -> None:
        self._engine = engine or StockfishEngine()
        self._owns_engine = engine is None
        self.base_seconds = base_seconds
        self.increment = increment
        self.depth = depth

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
            temperature(rating, clock, self.base_seconds, self.increment),
        )

    def close(self) -> None:
        if self._owns_engine:
            self._engine.close()
