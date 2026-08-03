"""Navigate imported games and serve their engine-free baseline features."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from swindlefish.scoring import GameContext
from web.api.deps import get_context_or_none
from web.api.models import BaselineOut, GameDetailOut, PositionOut
from web.api.routes.import_ import GAME_STORE
from web.api.services.baselines import compute_baselines
from web.api.services.games import ParsedGame
from web.api.services.prefetch import PrefetchJob, start_prefetch

router = APIRouter(prefix="/api/games", tags=["games"])
PREFETCH_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="prefetch")
_ACTIVE_JOB: PrefetchJob | None = None


class PrefetchRequest(BaseModel):
    from_ply: int = Field(default=0, ge=0)


def _game(game_id: str) -> ParsedGame:
    game = GAME_STORE.get(game_id)
    if game is None:
        raise HTTPException(status_code=404, detail=f"no imported game {game_id!r}")
    return game


@router.get("/{game_id}")
def game_detail(game_id: str) -> GameDetailOut:
    game = _game(game_id)
    return GameDetailOut(
        game_id=game.game_id,
        white=game.white,
        black=game.black,
        white_rating=game.white_rating,
        black_rating=game.black_rating,
        result=game.result,
        time_control=game.time_control,
        base_seconds=game.base_seconds,
        increment=game.increment,
        has_evals=game.has_evals,
        positions=[
            PositionOut(
                ply=position.ply,
                fen=position.fen,
                played_uci=position.played_uci,
                stm_clock=position.stm_clock,
                opp_clock=position.opp_clock,
                eval_cp=position.eval_cp,
            )
            for position in game.positions
        ],
    )


@router.get("/{game_id}/positions/{ply}/baselines")
def position_baselines(game_id: str, ply: int) -> dict[str, list[BaselineOut]]:
    game = _game(game_id)
    position = next((item for item in game.positions if item.ply == ply), None)
    if position is None:
        raise HTTPException(status_code=404, detail=f"no ply {ply} in game {game_id!r}")

    stm_rating = game.white_rating if ply % 2 == 0 else game.black_rating
    opp_rating = game.black_rating if ply % 2 == 0 else game.white_rating
    baselines = compute_baselines(
        stm_clock=position.stm_clock or 0.0,
        opp_clock=position.opp_clock or 0.0,
        stm_rating=stm_rating or 0,
        opp_rating=opp_rating or 0,
        ply=position.ply,
        base_seconds=game.base_seconds,
        increment=game.increment,
        eval_cp=position.eval_cp,
    )
    return {
        "baselines": [BaselineOut.model_validate(item, from_attributes=True) for item in baselines]
    }


@router.post("/{game_id}/prefetch")
def prefetch_game(game_id: str, request: PrefetchRequest) -> dict[str, int]:
    """Warm each remaining position through the shared engine pool."""
    global _ACTIVE_JOB
    context = get_context_or_none()
    if context is None:
        raise HTTPException(status_code=503, detail="analysis engines unavailable")
    game = _game(game_id)
    if _ACTIVE_JOB is not None:
        _ACTIVE_JOB.cancel()

    requests: list[tuple[str, GameContext]] = []
    for position in game.positions:
        if position.ply < request.from_ply:
            continue
        white_to_move = position.ply % 2 == 0
        stm_rating = game.white_rating if white_to_move else game.black_rating
        opp_rating = game.black_rating if white_to_move else game.white_rating
        requests.append(
            (
                position.fen,
                GameContext(
                    stm_rating=stm_rating or 1500,
                    opp_rating=opp_rating or 1500,
                    stm_clock=(
                        game.base_seconds if position.stm_clock is None else position.stm_clock
                    ),
                    opp_clock=(
                        game.base_seconds if position.opp_clock is None else position.opp_clock
                    ),
                    base_seconds=game.base_seconds,
                    increment=game.increment,
                    ply=position.ply,
                ),
            )
        )
    _ACTIVE_JOB = start_prefetch(context, requests, executor=PREFETCH_EXECUTOR)
    return {"scheduled": len(requests)}
