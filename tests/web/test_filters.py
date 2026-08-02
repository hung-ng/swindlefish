from __future__ import annotations

from web.api.services.filters import compute_flags
from web.api.services.games import ParsedGame, ParsedPosition


def _position(ply: int, stm_clock: float, opp_clock: float, eval_cp: int | None):
    return ParsedPosition(
        ply=ply,
        fen="8/8/8/8/8/8/8/K6k w - - 0 1",
        played_uci=None,
        stm_clock=stm_clock,
        opp_clock=opp_clock,
        eval_cp=eval_cp,
    )


def _game(positions, *, has_evals=False, result="1-0"):
    return ParsedGame(
        game_id="g",
        white="alice",
        black="bob",
        white_rating=1500,
        black_rating=1500,
        result=result,
        time_control="300+0",
        base_seconds=300.0,
        increment=0.0,
        has_evals=has_evals,
        positions=positions,
    )


def test_scramble_and_clock_swing_are_detected() -> None:
    flags = compute_flags(_game([_position(11, 20.0, 250.0, None)]))
    assert flags.entered_scramble is True
    assert flags.max_clock_swing == 230.0


def test_eval_free_games_report_saved_filter_as_unavailable() -> None:
    assert compute_flags(_game([_position(10, 300.0, 300.0, None)])).was_losing_and_saved is None


def test_a_win_or_draw_from_a_lost_position_counts_as_saved() -> None:
    position = _position(10, 100.0, 100.0, -800)
    assert compute_flags(_game([position], has_evals=True)).was_losing_and_saved is True
    assert (
        compute_flags(_game([position], has_evals=True, result="1/2-1/2")).was_losing_and_saved
        is True
    )
    losing = compute_flags(_game([position], has_evals=True, result="0-1"))
    assert losing.was_losing_and_saved is False
