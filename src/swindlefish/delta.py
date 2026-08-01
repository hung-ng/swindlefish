"""Practical uplift and the time-resource measure used to slice it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import chess

if TYPE_CHECKING:
    from swindlefish.scoring import MoveScore

EXPECTED_REMAINING_MOVES = 20


def pressure(
    stm_clock: float,
    base_seconds: float,
    increment: float,
    expected_remaining_moves: int = EXPECTED_REMAINING_MOVES,
) -> float:
    """Return remaining spendable time as a fraction of total spendable time.

    Despite the historical name, larger values mean a more comfortable clock;
    values near zero mean severe pressure. Future increment is credited to both
    numerator and denominator. Crediting it only to the denominator would make
    increment games appear *more* pressured at the same clock, reversing the
    measured effect.
    """
    if stm_clock <= 0:
        return 0.0
    future_increment = max(0.0, increment) * max(0, expected_remaining_moves)
    total_spendable = base_seconds + future_increment
    if total_spendable <= 0:
        return 0.0
    remaining_spendable = stm_clock + future_increment
    return remaining_spendable / total_spendable


def delta(ranked: list[MoveScore], engine_best: chess.Move) -> float:
    """Practical expected-score uplift over choosing Stockfish's top move.

    This definition is nonnegative when ``ranked`` contains the engine move and
    gives the metric an operational meaning: how much expected human result is
    gained by following the practical ranking instead of the objective ranking.
    """
    if not ranked:
        return 0.0
    best_practical = max(item.practical_score for item in ranked)
    for item in ranked:
        if item.move == engine_best:
            return best_practical - item.practical_score
    return best_practical - min(item.practical_score for item in ranked)
