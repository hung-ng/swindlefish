"""Rank chess moves by expected result against a modelled human opponent."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import chess

from swindlefish.engines.stockfish import DEFAULT_DEPTH, DEFAULT_MULTIPV, Score
from swindlefish.opponent import DEFAULT_TOP_K, OpponentModel
from swindlefish.winprob.model import WinProbModel


class EvaluationEngine(Protocol):
    """The objective engine operations practical scoring consumes."""

    def evaluate(self, board: chess.Board, depth: int = DEFAULT_DEPTH) -> Score: ...

    def candidates(
        self,
        board: chess.Board,
        multipv: int = DEFAULT_MULTIPV,
        depth: int = DEFAULT_DEPTH,
    ) -> list[tuple[chess.Move, Score]]: ...


@dataclass(frozen=True, slots=True)
class GameContext:
    """Player and clock inputs shared across a scoring pass."""

    stm_rating: int
    opp_rating: int
    stm_clock: float
    opp_clock: float
    base_seconds: float
    increment: float
    ply: int = 0


# A reply must cost at least this much win probability, relative to the opponent's
# best available reply, to count as "walking into" a trap for `trap_mass`.
TRAP_MASS_THRESHOLD = 0.10


@dataclass(frozen=True, slots=True)
class MoveScore:
    """A practical score together with the evidence that produced it."""

    move: chess.Move
    practical_score: float
    replies: dict[chess.Move, float]
    trap_value: float
    engine_score: Score
    trap_ev: float = 0.0
    trap_mass: float = 0.0


def _time_control(ctx: GameContext) -> str:
    def render(value: float) -> str:
        number = float(value)
        return str(int(number)) if number.is_integer() else str(number)

    return f"{render(ctx.base_seconds)}+{render(ctx.increment)}"


def _predict(winprob: WinProbModel, eval_cp: int, ctx: GameContext, ply: int) -> float:
    return winprob.predict(
        eval_cp,
        ctx.stm_rating,
        ctx.opp_rating,
        ctx.stm_clock,
        ctx.opp_clock,
        ply,
        _time_control(ctx),
    )


def _terminal_score(board: chess.Board, our_color: chess.Color) -> float | None:
    if not board.is_game_over():
        return None
    outcome = board.outcome()
    if outcome is None or outcome.winner is None:
        return 0.5
    return 1.0 if outcome.winner == our_color else 0.0


def score_move(
    board: chess.Board,
    move: chess.Move,
    ctx: GameContext,
    *,
    engine: EvaluationEngine,
    opponent: OpponentModel,
    winprob: WinProbModel,
    top_k: int = DEFAULT_TOP_K,
    depth: int = DEFAULT_DEPTH,
) -> MoveScore:
    """Expected score after ``move`` over the opponent's likely replies."""
    return _score_move(
        board,
        move,
        ctx,
        engine=engine,
        opponent=opponent,
        winprob=winprob,
        top_k=top_k,
        depth=depth,
        candidate_score=None,
    )


def _score_move(
    board: chess.Board,
    move: chess.Move,
    ctx: GameContext,
    *,
    engine: EvaluationEngine,
    opponent: OpponentModel,
    winprob: WinProbModel,
    top_k: int,
    depth: int,
    candidate_score: Score | None,
) -> MoveScore:
    if move not in board.legal_moves:
        raise ValueError(f"illegal move {move.uci()} for {board.fen()}")

    our_color = board.turn
    after = board.copy(stack=False)
    after.push(move)

    engine_score = candidate_score or engine.evaluate(after, depth=depth).negate()
    terminal = _terminal_score(after, our_color)
    if terminal is not None:
        return MoveScore(move, terminal, {}, 0.0, engine_score)

    raw_replies = opponent.replies(after, ctx.opp_rating, ctx.opp_clock, top_k=top_k)
    legal_replies = {
        reply: probability
        for reply, probability in raw_replies.items()
        if reply in after.legal_moves and probability > 0
    }
    probability_sum = sum(legal_replies.values())
    if probability_sum <= 0:
        practical = _predict(winprob, engine_score.scalar, ctx, ctx.ply + 1)
        return MoveScore(move, practical, {}, 0.0, engine_score)
    replies = {
        reply: probability / probability_sum for reply, probability in legal_replies.items()
    }

    total = 0.0
    scores_by_reply: dict[chess.Move, float] = {}
    for reply, probability in replies.items():
        resulting = after.copy(stack=False)
        resulting.push(reply)
        leaf_terminal = _terminal_score(resulting, our_color)
        if leaf_terminal is None:
            our_eval = engine.evaluate(resulting, depth=depth).scalar
            leaf_score = _predict(winprob, our_eval, ctx, ctx.ply + 2)
        else:
            leaf_score = leaf_terminal
        scores_by_reply[reply] = leaf_score
        total += probability * leaf_score

    # Scores are from *our* point of view, so the opponent's best reply is the one
    # that minimises them and every other reply scores at or above it.
    most_likely = max(replies, key=replies.get)
    best_for_opponent = min(scores_by_reply, key=scores_by_reply.get)
    floor = scores_by_reply[best_for_opponent]
    trap_value = scores_by_reply[most_likely] - floor

    # `trap_value` compares two single replies and is blind to how much probability
    # the losing one carries, which is why widening the reply support left it flat
    # (ADR 004). These two weight the reply by its probability instead: `trap_ev` is
    # the win probability the opponent is expected to concede by playing like a
    # human, and `trap_mass` is the share of the distribution that concedes a
    # material amount — "they walk into it X% of the time".
    trap_ev = total - floor
    trap_mass = sum(
        probability
        for reply, probability in replies.items()
        if scores_by_reply[reply] - floor >= TRAP_MASS_THRESHOLD
    )
    return MoveScore(
        move, total, replies, trap_value, engine_score, trap_ev, trap_mass
    )


def rank_moves(
    board: chess.Board,
    ctx: GameContext,
    *,
    engine: EvaluationEngine,
    opponent: OpponentModel,
    winprob: WinProbModel,
    multipv: int = DEFAULT_MULTIPV,
    top_k: int = DEFAULT_TOP_K,
    depth: int = DEFAULT_DEPTH,
) -> list[MoveScore]:
    """Score objective candidates and return them best-practical first."""
    candidates = engine.candidates(board, multipv=multipv, depth=depth)
    scored = [
        _score_move(
            board,
            move,
            ctx,
            engine=engine,
            opponent=opponent,
            winprob=winprob,
            top_k=top_k,
            depth=depth,
            candidate_score=engine_score,
        )
        for move, engine_score in candidates
    ]
    return sorted(scored, key=lambda item: -item.practical_score)
