"""Choose tempting captures and select positions from `data/trap_probe.json`.

Both Plan 011 instruments must draw from *bit-identical* position pools: the stratified
comparison joins Maia's bait weight to the scorer's rank on `(fen, move)`, and any drift
between the two selections silently shrinks the join rather than failing. So the filter
lives here rather than being duplicated per script.

The filter is ADR 013's own caveat, applied. 26.2% of the probe's records have
`apparent_cp` at or below -9000, meaning the candidate already scores as
forced-mate-against, where "looks like a blunder" is not a meaningful description.
Restricting to real choices with a non-mate evaluation leaves 838 records over 215
unique positions; additionally excluding traps inside Stockfish's top five — the
population depth-1 multipv-5 structurally could not see — leaves 736 over **188 unique
FENs**, which is the pool ADR 015 measured and the ceiling Plan 011 plans around.
"""

from __future__ import annotations

import json
from pathlib import Path

import chess

from swindlefish.engines.stockfish import StockfishEngine

MIN_LEGAL_MOVES = 8
MIN_APPARENT_CP = -9000

# The population depth-1 multipv-5 structurally could not see.
MIN_PROBE_RANK = 5

PIECE_VALUE = {
    chess.PAWN: 100,
    chess.KNIGHT: 320,
    chess.BISHOP: 330,
    chess.ROOK: 500,
    chess.QUEEN: 900,
}


def highest_value_capture(board: chess.Board, *, include_en_passant: bool) -> chess.Move | None:
    """Keep the first legal move in a tie, as in the original studies."""
    best_capture = None
    best_value = 0
    for move in board.legal_moves:
        piece = board.piece_type_at(move.to_square)
        if piece is None:
            if not (include_en_passant and board.is_en_passant(move)):
                continue
            piece = chess.PAWN
        value = PIECE_VALUE.get(piece, 0)
        if value > best_value:
            best_value = value
            best_capture = move
    return best_capture


def natural_reply(board: chess.Board, engine: StockfishEngine, depth: int) -> chess.Move | None:
    """ADR 013 took the most valuable piece on a target square, skipping en passant."""
    capture = highest_value_capture(board, include_en_passant=False)
    if capture is not None:
        return capture
    replies = engine.candidates(board, multipv=1, depth=depth)
    return replies[0][0] if replies else None


def load_positions(path: Path, limit: int, *, outside_top5: bool) -> list[dict]:
    """One record per unique FEN, filtered to genuine traps in genuine choices.

    Deterministic in file order, so a smaller `limit` is always a prefix of a larger
    one — that is what makes the 120 positions of ADR 014/015 a subset of Plan 011's
    188 and the paired comparisons valid.
    """
    if not path.exists():
        raise SystemExit(
            f"{path} not found. For probe options, run\n"
            "  uv run python research/scripts/move_selection/trap_probe.py --help"
        )
    records = json.loads(path.read_text())["trap_positions"]
    seen: set[str] = set()
    chosen: list[dict] = []
    for record in records:
        if record["legal_moves"] < MIN_LEGAL_MOVES:
            continue
        if record["apparent_cp"] <= MIN_APPARENT_CP:
            continue
        if outside_top5 and record["rank"] <= MIN_PROBE_RANK:
            continue
        if record["fen"] in seen:
            continue
        seen.add(record["fen"])
        chosen.append(record)
        if len(chosen) >= limit:
            break
    return chosen
