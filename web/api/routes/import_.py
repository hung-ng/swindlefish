"""Fetch and shortlist games from one supported source."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from web.api.models import GameSummaryOut, ImportRequest
from web.api.services.filters import compute_flags
from web.api.services.games import ParsedGame
from web.api.services.sources import get_source

router = APIRouter(prefix="/api", tags=["import"])

GAME_STORE: dict[str, ParsedGame] = {}


@router.post("/import")
async def import_games(request: ImportRequest) -> dict[str, list[GameSummaryOut]]:
    """Fetch recent games, derive the free filters, and keep them in memory."""
    try:
        source = get_source(request.source)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    try:
        games = await source.fetch_games(request.username, limit=request.limit)
    except Exception as error:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"source fetch failed: {error}") from error

    summaries: list[GameSummaryOut] = []
    for game in games:
        GAME_STORE[game.game_id] = game
        flags = compute_flags(game)
        summaries.append(
            GameSummaryOut(
                game_id=game.game_id,
                white=game.white,
                black=game.black,
                white_rating=game.white_rating,
                black_rating=game.black_rating,
                result=game.result,
                time_control=game.time_control,
                has_evals=game.has_evals,
                source_carries_evals=source.carries_evals,
                entered_scramble=flags.entered_scramble,
                max_clock_swing=flags.max_clock_swing,
                was_losing_and_saved=flags.was_losing_and_saved,
            )
        )
    return {"games": summaries}
