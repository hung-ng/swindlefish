"""Whole-game records for history-aware curves (curve v4).

`extract.py` turns a game into independent positions and drops everything between
them. A curve that reads a position's history (how fast each player has been moving,
how the eval has swung, how much material is left) needs the whole game, so this
module keeps one record per game with per-ply arrays. Positions are sampled from
those arrays later, which lets the history features change without re-extracting.

Array alignment, per ply index `i` (ply 0 is White's first move):

- `eval_cp[i]`, `mate_in[i]`, `clock[i]`: read from move `i`'s comment, so they
  describe the position *after* move `i`. White point of view, as Lichess writes them.
  Exactly one of `eval_cp[i]` and `mate_in[i]` is set when the comment has an eval;
  both are None when it has none. `clock[i]` is the mover's clock after move `i`.
- `material[i]`, `legal_moves[i]`, `in_check[i]`: describe the position *before*
  move `i`, the position a record at ply `i` is about.

A record at ply `i` therefore uses `eval_cp[i - 1]` for its own eval, exactly as
`extract_positions` does (ADR 022), and may use any array entry before that.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import chess
import chess.pgn

from swindlefish.data.extract import ineligible_reason, parse_headers

# Chess.com writes tenths of a second; Lichess writes whole seconds.
_CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d{2}):(\d{2}(?:\.\d+)?)\]")
_EVAL_RE = re.compile(r"\[%eval\s+(#?-?[\d.]+)")

_RESULT_TO_WHITE_SCORE = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}

# Order of the per-ply material counts: White's pieces, then Black's.
MATERIAL_PIECES = (chess.PAWN, chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
MATERIAL_WIDTH = 2 * len(MATERIAL_PIECES)


@dataclass(slots=True)
class GameRecord:
    """One game with per-ply arrays. See the module docstring for alignment."""

    site: str
    white_elo: int
    black_elo: int
    base_seconds: int
    increment: int
    white_score: float
    termination: str
    white_title: str
    black_title: str
    moves: list[str] = field(default_factory=list)
    eval_cp: list[int | None] = field(default_factory=list)
    mate_in: list[int | None] = field(default_factory=list)
    clock: list[float | None] = field(default_factory=list)
    material: list[int] = field(default_factory=list)
    """`MATERIAL_WIDTH` counts per ply, flattened."""
    legal_moves: list[int] = field(default_factory=list)
    in_check: list[bool] = field(default_factory=list)

    @property
    def plies(self) -> int:
        return len(self.moves)


def parse_clock(comment: str) -> float | None:
    match = _CLK_RE.search(comment)
    if match is None:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def parse_eval(comment: str) -> tuple[int | None, int | None]:
    """`(eval_cp, mate_in)` from a comment, White POV; `(None, None)` without one."""
    match = _EVAL_RE.search(comment)
    if match is None:
        return None, None
    token = match.group(1)
    if token.startswith("#"):
        return None, int(token[1:])
    return round(float(token) * 100), None


def parse_time_control(time_control: str) -> tuple[int, int] | None:
    """`"180+2"` -> `(180, 2)`; `"180"` -> `(180, 0)`; None for daily and unknown."""
    base, sep, increment = time_control.partition("+")
    try:
        return int(base), int(increment) if sep else 0
    except ValueError:
        return None


def material_counts(board: chess.Board) -> list[int]:
    counts = []
    for color in (chess.WHITE, chess.BLACK):
        for piece in MATERIAL_PIECES:
            counts.append(len(board.pieces(piece, color)))
    return counts


def extract_game(game_text: str, *, require_eval: bool = True) -> GameRecord | None:
    """Parse one PGN into a `GameRecord`, or None when the game is not usable.

    Applies the same header filters as `extract_positions` (finished result,
    `Normal` or `Time forfeit` termination, no BOT, integer ratings) plus a
    parseable real-time control. `require_eval=False` keeps games without
    `[%eval]`, for sources such as chess.com whose evals are scored afterwards.
    Every move must carry a clock, and the game must start from the standard
    position.
    """
    headers = parse_headers(game_text)
    if ineligible_reason(headers) is not None:
        return None
    if require_eval and "[%eval" not in game_text:
        return None
    parsed = parse_time_control(headers.get("TimeControl", ""))
    if parsed is None:
        return None
    # Games from a set-up position (odds games, chess.com "from position") are not
    # the population the curve describes, and every replay assumes the standard start.
    if headers.get("SetUp") == "1" or "FEN" in headers:
        return None

    game = chess.pgn.read_game(io.StringIO(game_text))
    if game is None or game.errors:
        return None

    record = GameRecord(
        # chess.com writes Site "Chess.com" on every game; its game URL is Link.
        site=headers.get("Link", "") or headers.get("Site", ""),
        white_elo=int(headers["WhiteElo"]),
        black_elo=int(headers["BlackElo"]),
        base_seconds=parsed[0],
        increment=parsed[1],
        white_score=_RESULT_TO_WHITE_SCORE[headers["Result"]],
        termination=headers["Termination"],
        white_title=headers.get("WhiteTitle", ""),
        black_title=headers.get("BlackTitle", ""),
    )
    board = game.board()
    try:
        for node in game.mainline():
            record.material.extend(material_counts(board))
            record.legal_moves.append(board.legal_moves.count())
            record.in_check.append(board.is_check())
            record.moves.append(node.move.uci())
            eval_cp, mate_in = parse_eval(node.comment)
            record.eval_cp.append(eval_cp)
            record.mate_in.append(mate_in)
            clock = parse_clock(node.comment)
            if clock is None:
                return None
            record.clock.append(clock)
            board.push(node.move)
    except (AssertionError, ValueError):
        return None
    if record.plies < 2:
        return None
    return record
