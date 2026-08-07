"""Turn raw PGN game text into `PositionRecord`s.

Deliberately regex-based rather than going through `python-chess`'s PGN reader. We
need only the headers and the `[%eval]`/`[%clk]` annotations, never the board, and
skipping move legality checking is roughly an order of magnitude faster — which
decides whether Phase 2 is a coffee break or an afternoon.

The one genuinely error-prone part is point of view. Lichess writes `[%eval]` from
**White's** perspective throughout, while `PositionRecord` mandates side-to-move.
The flip happens here, once, and everything downstream can forget about it.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from swindlefish.data.schema import PositionRecord

# Header lines: [Key "Value"]
_HEADER_RE = re.compile(r'^\[(\w+)\s+"(.*)"\]\s*$', re.MULTILINE)

# A move number followed by its SAN and the annotation comment. Both eval and clk
# are optional and may appear in either order, so they are pulled from the comment
# body separately rather than being baked into one pattern.
_MOVE_RE = re.compile(r"\{([^}]*)\}")

_EVAL_RE = re.compile(r"\[%eval\s+(#?-?[\d.]+)\]")
_CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d{2}):(\d{2})")

_RESULT_TO_WHITE_SCORE = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}


def parse_headers(game_text: str) -> dict[str, str]:
    """Extract the PGN tag pairs as a plain dict."""
    return dict(_HEADER_RE.findall(game_text))


def _parse_eval(token: str) -> tuple[int | None, int | None]:
    """Parse an `[%eval]` token into `(eval_cp, mate_in)`, White POV.

    Returns exactly one non-None value, matching the schema's invariant.
    """
    if token.startswith("#"):
        return None, int(token[1:])
    # Lichess writes pawns with two decimals; centipawns are the internal unit.
    return round(float(token) * 100), None


def _parse_clock(comment: str) -> float | None:
    """Seconds remaining, from a `[%clk H:MM:SS]` annotation."""
    match = _CLK_RE.search(comment)
    if match is None:
        return None
    hours, minutes, seconds = (int(g) for g in match.groups())
    return float(hours * 3600 + minutes * 60 + seconds)


def extract_positions(game_text: str) -> list[PositionRecord]:
    """Extract every annotated position from one game.

    Returns an empty list when the game lacks evals, ratings or a decisive tag —
    roughly 92% of games, since only ~6-8% of Lichess games carry `[%eval]`.
    """
    headers = parse_headers(game_text)

    result_tag = headers.get("Result", "")
    if result_tag not in _RESULT_TO_WHITE_SCORE:
        return []
    white_score = _RESULT_TO_WHITE_SCORE[result_tag]

    try:
        white_elo = int(headers["WhiteElo"])
        black_elo = int(headers["BlackElo"])
    except (KeyError, ValueError):
        # Provisional or unrated players show "?" — no usable rating axis.
        return []

    time_control = headers.get("TimeControl", "")

    # The movetext is everything after the header block.
    body_start = game_text.rfind("]\n")
    movetext = game_text[body_start + 2 :] if body_start != -1 else game_text

    records: list[PositionRecord] = []
    # Clocks are reported *after* each move, so the clock relevant to a position is
    # the mover's previous reading. Seed with the base time from TimeControl so the
    # first few plies are not dropped.
    base_seconds = _base_time_seconds(time_control)
    last_clock = {0: base_seconds, 1: base_seconds}

    for ply, comment in enumerate(_MOVE_RE.findall(movetext)):
        # ply 0 is White's first move, so even ply == White to move.
        side = ply % 2
        white_to_move = side == 0

        eval_match = _EVAL_RE.search(comment)
        clock = _parse_clock(comment)

        stm_clock = last_clock[side]
        opp_clock = last_clock[1 - side]

        if eval_match is not None and stm_clock is not None and opp_clock is not None:
            eval_cp, mate_in = _parse_eval(eval_match.group(1))
            # Flip White-POV annotations to side-to-move POV.
            if not white_to_move:
                eval_cp = -eval_cp if eval_cp is not None else None
                mate_in = -mate_in if mate_in is not None else None
            result = white_score if white_to_move else 1.0 - white_score

            records.append(
                PositionRecord(
                    eval_cp=eval_cp,
                    mate_in=mate_in,
                    stm_rating=white_elo if white_to_move else black_elo,
                    opp_rating=black_elo if white_to_move else white_elo,
                    stm_clock=stm_clock,
                    opp_clock=opp_clock,
                    ply=ply,
                    time_control=time_control,
                    result=result,
                )
            )

        if clock is not None:
            last_clock[side] = clock

    return records


def _base_time_seconds(time_control: str) -> float | None:
    """Base time from a `"300+0"` style tag, or None when unparseable."""
    if "+" not in time_control:
        return None
    base, _, _increment = time_control.partition("+")
    try:
        return float(base)
    except ValueError:
        # Correspondence games use "-"; they have no meaningful clock axis.
        return None


def iter_records(games: Iterator[str]) -> Iterator[PositionRecord]:
    """Flatten a stream of game texts into a stream of records."""
    for game_text in games:
        yield from extract_positions(game_text)
