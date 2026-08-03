"""Parse PGN into the side-to-move-relative positions the UI navigates."""

from __future__ import annotations

import io
from dataclasses import dataclass

import chess
import chess.pgn


@dataclass(frozen=True, slots=True)
class ParsedPosition:
    """One position, shaped like the fitting dataset's position record."""

    ply: int
    fen: str
    played_uci: str | None
    stm_clock: float | None
    opp_clock: float | None
    eval_cp: int | None


@dataclass(frozen=True, slots=True)
class ParsedGame:
    """A game and each position from its initial board through its final board."""

    game_id: str
    white: str
    black: str
    white_rating: int | None
    black_rating: int | None
    result: str
    time_control: str
    base_seconds: float
    increment: float
    has_evals: bool
    positions: list[ParsedPosition]


def parse_time_control(value: str) -> tuple[float, float]:
    """Split a simple PGN time-control tag into base and increment seconds."""
    if not value or "-" in value:
        return (0.0, 0.0)
    head, _, tail = value.partition("+")
    try:
        base = float(head)
    except ValueError:
        return (0.0, 0.0)
    try:
        increment = float(tail) if tail else 0.0
    except ValueError:
        increment = 0.0
    return (base, increment)


def _rating(header: str | None) -> int | None:
    if not header:
        return None
    try:
        return int(header)
    except ValueError:
        return None


def _white_eval_cp(node: chess.pgn.GameNode) -> int | None:
    evaluation = node.eval()
    if evaluation is None:
        return None
    score = evaluation.white()
    centipawns = score.score()
    if centipawns is not None:
        return int(centipawns)
    mate = score.mate()
    if mate is None:
        return None
    return 10000 if mate > 0 else -10000


def parse_pgn(pgn_text: str, game_id: str) -> ParsedGame | None:
    """Parse one PGN into a game, returning ``None`` for malformed input."""
    try:
        game = chess.pgn.read_game(io.StringIO(pgn_text))
    except (ValueError, UnicodeError):
        return None
    if (
        game is None
        or game.headers.get("White") in {None, "?"}
        or game.headers.get("Black") in {None, "?"}
    ):
        return None

    headers = game.headers
    base_seconds, increment = parse_time_control(headers.get("TimeControl", ""))
    clocks: list[float | None] = [base_seconds or None, base_seconds or None]
    positions: list[ParsedPosition] = []
    board = game.board()
    node: chess.pgn.GameNode = game
    ply = 0
    has_evals = False

    while True:
        next_node = node.next()
        white_eval = _white_eval_cp(node) if node.parent is not None else None
        if white_eval is not None:
            has_evals = True

        stm_index = 0 if board.turn == chess.WHITE else 1
        positions.append(
            ParsedPosition(
                ply=ply,
                fen=board.fen(),
                played_uci=next_node.move.uci() if next_node is not None else None,
                stm_clock=clocks[stm_index],
                opp_clock=clocks[1 - stm_index],
                eval_cp=(
                    None
                    if white_eval is None
                    else white_eval
                    if board.turn == chess.WHITE
                    else -white_eval
                ),
            )
        )
        if next_node is None:
            break

        mover_index = 0 if board.turn == chess.WHITE else 1
        move_clock = next_node.clock()
        if move_clock is not None:
            clocks[mover_index] = float(move_clock)
        board.push(next_node.move)
        node = next_node
        ply += 1

    return ParsedGame(
        game_id=game_id,
        white=headers.get("White", ""),
        black=headers.get("Black", ""),
        white_rating=_rating(headers.get("WhiteElo")),
        black_rating=_rating(headers.get("BlackElo")),
        result=headers.get("Result", "*"),
        time_control=headers.get("TimeControl", ""),
        base_seconds=base_seconds,
        increment=increment,
        has_evals=has_evals,
        positions=positions,
    )
