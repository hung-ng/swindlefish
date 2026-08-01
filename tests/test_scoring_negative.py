"""Safety gate: practical scoring must not invent nonsense from equal positions."""

from __future__ import annotations

import shutil
from pathlib import Path

import chess
import pytest

from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.opponent import StockfishNoise
from swindlefish.scoring import GameContext, rank_moves
from swindlefish.winprob.model import FittedWinProb

FIT_PATH = Path("data/winprob_fit.json")

needs_everything = pytest.mark.skipif(
    shutil.which("stockfish") is None or not FIT_PATH.exists(),
    reason="requires stockfish and a fitted win-probability model",
)

BALANCED_FENS = [
    chess.STARTING_FEN,
    "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3",
    "rnbqkb1r/pppp1ppp/5n2/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 4 3",
]

CTX = GameContext(
    stm_rating=1500,
    opp_rating=1500,
    stm_clock=300.0,
    opp_clock=300.0,
    base_seconds=300.0,
    increment=0.0,
)


@needs_everything
@pytest.mark.parametrize("fen", BALANCED_FENS)
def test_top_move_stays_close_to_engine_in_balanced_positions(fen):
    board = chess.Board(fen)
    winprob = FittedWinProb.load(FIT_PATH)

    with StockfishEngine() as engine:
        opponent = StockfishNoise(engine=engine, depth=8)
        engine_candidates = engine.candidates(board, multipv=5, depth=10)
        ranked = rank_moves(
            board,
            CTX,
            engine=engine,
            opponent=opponent,
            winprob=winprob,
            multipv=5,
            top_k=3,
            depth=8,
        )

    assert ranked
    assert ranked[0].move in {move for move, _ in engine_candidates}
    best_engine_cp = engine_candidates[0][1].scalar
    assert ranked[0].engine_score.scalar >= best_engine_cp - 100


@needs_everything
def test_practical_scores_stay_close_when_position_is_equal():
    board = chess.Board(BALANCED_FENS[0])
    winprob = FittedWinProb.load(FIT_PATH)

    with StockfishEngine() as engine:
        opponent = StockfishNoise(engine=engine, depth=8)
        ranked = rank_moves(
            board,
            CTX,
            engine=engine,
            opponent=opponent,
            winprob=winprob,
            multipv=5,
            top_k=3,
            depth=8,
        )

    spread = ranked[0].practical_score - ranked[-1].practical_score
    assert spread < 0.15, f"practical scores spread {spread:.3f} in an equal position"
