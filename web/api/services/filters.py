"""Import-time filters computed from PGN annotations without engine access."""

from __future__ import annotations

from dataclasses import dataclass

from swindlefish.delta import pressure
from web.api.services.games import ParsedGame

SCRAMBLE_PRESSURE = 0.15
LOSING_CP = -300


@dataclass(frozen=True, slots=True)
class FilterFlags:
    """PGN-derived properties used to shortlist games worth opening."""

    entered_scramble: bool
    max_clock_swing: float
    was_losing_and_saved: bool | None


def _saved(game: ParsedGame) -> bool | None:
    if not game.has_evals or game.result not in {"1-0", "0-1", "1/2-1/2"}:
        return None

    for position in game.positions:
        if position.eval_cp is None or position.eval_cp > LOSING_CP:
            continue
        loser_is_white = position.ply % 2 == 0
        if game.result == "1/2-1/2":
            return True
        winner_is_white = game.result == "1-0"
        if loser_is_white == winner_is_white:
            return True
    return False


def compute_flags(game: ParsedGame) -> FilterFlags:
    """Compute the free import filters for one game."""
    entered_scramble = False
    max_swing = 0.0
    for position in game.positions:
        if position.stm_clock is None or position.opp_clock is None:
            continue
        max_swing = max(max_swing, abs(position.stm_clock - position.opp_clock))
        if any(
            pressure(clock, game.base_seconds, game.increment) <= SCRAMBLE_PRESSURE
            for clock in (position.stm_clock, position.opp_clock)
        ):
            entered_scramble = True
    return FilterFlags(
        entered_scramble=entered_scramble,
        max_clock_swing=max_swing,
        was_losing_and_saved=_saved(game),
    )
