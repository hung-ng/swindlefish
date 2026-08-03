"""Score a position through the process-wide warm engines."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from swindlefish.scoring import GameContext
from web.api.deps import AnalysisContext, get_analysis_context
from web.api.models import AnalysisOut, AnalysisRequest
from web.api.services.analyze import analyze_position

router = APIRouter(prefix="/api", tags=["analysis"])


@router.post("/analysis")
def analyse(
    request: AnalysisRequest,
    context: Annotated[AnalysisContext, Depends(get_analysis_context)],
) -> AnalysisOut:
    ctx = GameContext(
        stm_rating=request.stm_rating,
        opp_rating=request.opp_rating,
        stm_clock=request.stm_clock,
        opp_clock=request.opp_clock,
        base_seconds=request.base_seconds,
        increment=request.increment,
        ply=request.ply,
    )
    try:
        view = context.run(lambda: analyze_position(context, fen=request.fen, ctx=ctx))
    except ValueError as error:
        raise HTTPException(status_code=400, detail=f"invalid position: {error}") from error
    return AnalysisOut.model_validate(view, from_attributes=True)
