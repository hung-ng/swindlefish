"""Adapt the package's practical-scoring output into the web response shape."""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass

import chess

from swindlefish.scoring import GameContext, MoveScore, rank_moves

SCRAMBLE_CLOCK_SECONDS = 120.0
MAIA_CLOCK_CAVEAT = (
    "Maia has no clock axis, and ADR 002 found its rating-shift proxy invalid below "
    "about two minutes. This reply distribution does not model the opponent's time pressure."
)


@dataclass(frozen=True, slots=True)
class ReplyView:
    uci: str
    san: str
    probability: float


@dataclass(frozen=True, slots=True)
class CandidateView:
    uci: str
    san: str
    eval_cp: int | None
    mate: int | None
    practical_score: float
    trap_value: float
    trap_ev: float
    trap_mass: float
    is_engine_top: bool
    replies: list[ReplyView]
    reply_entropy: float
    top_reply_probability: float


@dataclass(frozen=True, slots=True)
class AnalysisView:
    fen: str
    candidates: list[CandidateView]
    is_scramble: bool
    maia_clock_caveat: str | None


def entropy(probabilities: Iterable[float]) -> float:
    """Return Shannon entropy in nats, ignoring zero-probability terms."""
    return -sum(
        probability * math.log(probability) for probability in probabilities if probability > 0
    )


def is_scramble(clock_seconds: float | None) -> bool:
    """Whether Maia is being read in the clock regime ADR 002 flags."""
    return clock_seconds is not None and clock_seconds < SCRAMBLE_CLOCK_SECONDS


def _reply_views(board: chess.Board, replies: dict[chess.Move, float]) -> list[ReplyView]:
    views: list[ReplyView] = []
    for move, probability in sorted(replies.items(), key=lambda item: -item[1]):
        try:
            san = board.san(move)
        except (AssertionError, ValueError):
            san = move.uci()
        views.append(ReplyView(uci=move.uci(), san=san, probability=probability))
    return views


def build_analysis_view(
    board: chess.Board,
    ranked: list[MoveScore],
    *,
    engine_top: chess.Move | None,
    is_scramble: bool,
) -> AnalysisView:
    """Convert computed move scores without changing their ranking."""
    candidates: list[CandidateView] = []
    for item in ranked:
        try:
            san = board.san(item.move)
        except (AssertionError, ValueError):
            san = item.move.uci()
        after = board.copy(stack=False)
        after.push(item.move)
        replies = _reply_views(after, item.replies)
        probabilities = [reply.probability for reply in replies]
        candidates.append(
            CandidateView(
                uci=item.move.uci(),
                san=san,
                eval_cp=item.engine_score.cp,
                mate=item.engine_score.mate,
                practical_score=item.practical_score,
                trap_value=item.trap_value,
                trap_ev=item.trap_ev,
                trap_mass=item.trap_mass,
                is_engine_top=engine_top is not None and item.move == engine_top,
                replies=replies,
                reply_entropy=entropy(probabilities),
                top_reply_probability=max(probabilities, default=0.0),
            )
        )
    return AnalysisView(
        fen=board.fen(),
        candidates=candidates,
        is_scramble=is_scramble,
        maia_clock_caveat=MAIA_CLOCK_CAVEAT if is_scramble else None,
    )


def analyze_position(context, *, fen: str, ctx: GameContext) -> AnalysisView:
    """Score one position through the shared, serialised resources."""
    board = chess.Board(fen)
    with context.lock:
        engine_candidates = context.engine.candidates(board)
        engine_top = engine_candidates[0][0] if engine_candidates else None
        ranked = rank_moves(
            board,
            ctx,
            engine=context.engine,
            opponent=context.opponent,
            winprob=context.winprob,
        )
    return build_analysis_view(
        board,
        ranked,
        engine_top=engine_top,
        is_scramble=is_scramble(ctx.opp_clock),
    )
