from __future__ import annotations

import math

import chess

from swindlefish.engines.stockfish import Score
from swindlefish.scoring import MoveScore
from web.api.services.analyze import MAIA_CLOCK_CAVEAT, build_analysis_view, entropy, is_scramble


def _move_score(uci: str, practical: float, cp: int) -> MoveScore:
    return MoveScore(
        move=chess.Move.from_uci(uci),
        practical_score=practical,
        replies={chess.Move.from_uci("e7e5"): 0.75, chess.Move.from_uci("c7c5"): 0.25},
        trap_value=0.1,
        engine_score=Score.from_cp(cp),
        trap_ev=0.05,
        trap_mass=0.25,
    )


def test_entropy_reference_points() -> None:
    assert entropy([1.0]) == 0.0
    assert math.isclose(entropy([1 / 20] * 20), math.log(20), rel_tol=1e-9)
    assert math.isclose(entropy([0.5, 0.5, 0.0]), math.log(2), rel_tol=1e-9)


def test_analysis_view_preserves_ranking_and_marks_engine_top() -> None:
    board = chess.Board()
    ranked = [_move_score("d2d4", 0.61, 20), _move_score("e2e4", 0.60, 35)]
    view = build_analysis_view(
        board,
        ranked,
        engine_top=chess.Move.from_uci("e2e4"),
        is_scramble=True,
    )
    assert [candidate.uci for candidate in view.candidates] == ["d2d4", "e2e4"]
    assert [candidate.uci for candidate in view.candidates if candidate.is_engine_top] == ["e2e4"]
    assert view.candidates[0].san == "d4"
    assert view.candidates[0].top_reply_probability == 0.75
    assert view.maia_clock_caveat == MAIA_CLOCK_CAVEAT


def test_scramble_threshold_is_two_minutes() -> None:
    assert is_scramble(90.0) is True
    assert is_scramble(200.0) is False
