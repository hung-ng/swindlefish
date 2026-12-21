"""Turn raw PGN game text into `PositionRecord`s.

The default path is regex-based rather than going through `python-chess`'s PGN
reader. The fit needs only the headers and the `[%eval]`/`[%clk]` annotations, and
skipping move legality checking is roughly an order of magnitude faster. Passing
`include_fen=True` replays the mainline with python-chess to add the pre-move FEN
and the played move; it produces the same records otherwise.

Two things are error-prone here, and both are settled once in this module.

**Alignment.** Lichess writes each comment *after* its move, so the `[%eval]` and
`[%clk]` in move N's comment describe the position after move N. A record describes
the position *before* move N, so it takes its eval from move N-1's comment and its
clocks from each player's latest earlier reading. The initial position has no prior
comment and is never a record. Until ADR 022 this module paired move N's own eval
with the position before it, so every row's eval already included the move about
to be played.

**Point of view.** Lichess writes `[%eval]` from **White's** perspective throughout,
while `PositionRecord` mandates side-to-move. The flip happens here, keyed on the
side to move in the record's position.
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
# A move can carry several comment blocks, for example `{ Black offers draw }` before
# the annotation block in dumps from 2026-06 on. The fast path counts one comment per
# move, so adjacent blocks are joined first; python-chess's replay joins them too.
_ADJACENT_COMMENTS_RE = re.compile(r"\}\s*\{")
_MOVE_NUMBER_RE = re.compile(r"\d+\.+")

_EVAL_RE = re.compile(r"\[%eval\s+(#?-?[\d.]+)\]")
_CLK_RE = re.compile(r"\[%clk\s+(\d+):(\d{2}):(\d{2})")

_RESULT_TO_WHITE_SCORE = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}
_ELIGIBLE_TERMINATIONS = {"Normal", "Time forfeit"}


def parse_headers(game_text: str) -> dict[str, str]:
    """Extract the PGN tag pairs as a plain dict."""
    return dict(_HEADER_RE.findall(game_text))


def ineligible_reason(headers: dict[str, str]) -> str | None:
    """Which header filter drops a game, or None when the headers are eligible.

    Checked in this order, and the first failure is returned: `"result"` (no
    finished result tag), `"termination"` (not `Normal` or `Time forfeit`), `"bot"`
    (either player titled BOT), `"rating"` (a rating that is not an integer;
    provisional players show "?"). `extract_positions` applies exactly these.
    """
    if headers.get("Result", "") not in _RESULT_TO_WHITE_SCORE:
        return "result"
    if headers.get("Termination", "") not in _ELIGIBLE_TERMINATIONS:
        return "termination"
    for key in ("WhiteTitle", "BlackTitle"):
        if headers.get(key, "").strip().upper() == "BOT":
            return "bot"
    try:
        int(headers["WhiteElo"])
        int(headers["BlackElo"])
    except (KeyError, ValueError):
        return "rating"
    return None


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


def extract_positions(
    game_text: str,
    *,
    include_fen: bool = False,
) -> list[PositionRecord]:
    """Extract one record per move whose pre-move position has an eval.

    Returns an empty list when the game lacks evals, ratings or a result tag, ends
    by a termination other than `Normal` or `Time forfeit`, or has a BOT player.
    Most Lichess games carry no `[%eval]` at all, so most games return here.
    """
    headers = parse_headers(game_text)
    if ineligible_reason(headers) is not None:
        return []
    white_score = _RESULT_TO_WHITE_SCORE[headers["Result"]]
    termination = headers["Termination"]
    white_elo = int(headers["WhiteElo"])
    black_elo = int(headers["BlackElo"])

    time_control = headers.get("TimeControl", "")

    # The movetext is everything after the header block.
    body_start = game_text.rfind("]\n")
    movetext = game_text[body_start + 2 :] if body_start != -1 else game_text
    # Unanalysed games are the large majority; reject them before any parsing,
    # which matters most for the python-chess replay.
    if "[%eval" not in movetext:
        return []

    replay: tuple[list[str], list[str], list[str]] | None = None
    if not include_fen:
        joined = _ADJACENT_COMMENTS_RE.sub(" ", movetext)
        parts = _MOVE_RE.split(joined)
        comments = parts[1::2]
        # A leading comment can conceal a later missing annotation in a count.
        # Require exactly one move before each block of adjacent comments.
        simple = (
            parts[-1].strip() in _RESULT_TO_WHITE_SCORE
            and "(" not in joined
            and all(len(_MOVE_NUMBER_RE.sub(" ", part).split()) == 1 for part in parts[:-1:2])
        )
        if not simple:
            mainline = _replay_mainline(game_text)
            if mainline is None:
                return []
            comments = mainline[2]
    else:
        replay = _replay_mainline(game_text)
        if replay is None:
            return []
        comments = replay[2]

    records: list[PositionRecord] = []
    # Clocks are reported *after* each move, so the clock relevant to a position is
    # the mover's previous reading. Seed with the base time from TimeControl so the
    # first few plies are not dropped.
    base_seconds = _base_time_seconds(time_control)
    last_clock = {0: base_seconds, 1: base_seconds}

    # White-POV eval written after the previous move: the eval of this position.
    previous_eval: tuple[int | None, int | None] | None = None

    for ply, comment in enumerate(comments):
        # ply 0 is White's first move, so even ply == White to move.
        side = ply % 2
        white_to_move = side == 0

        stm_clock = last_clock[side]
        opp_clock = last_clock[1 - side]

        if previous_eval is not None and stm_clock is not None and opp_clock is not None:
            eval_cp, mate_in = previous_eval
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
                    termination=termination,
                    fen=replay[0][ply] if replay is not None else None,
                    move_uci=replay[1][ply] if replay is not None else None,
                )
            )

        # This comment describes the position after the current move, which is the
        # next record's position.
        eval_match = _EVAL_RE.search(comment)
        previous_eval = _parse_eval(eval_match.group(1)) if eval_match is not None else None
        clock = _parse_clock(comment)
        if clock is not None:
            last_clock[side] = clock

    return records


def _replay_mainline(game_text: str) -> tuple[list[str], list[str], list[str]] | None:
    """Return pre-move FENs, UCI moves, and comments from a validated mainline."""
    import io

    import chess.pgn

    game = chess.pgn.read_game(io.StringIO(game_text))
    if game is None or game.errors:
        return None

    board = game.board()
    fens: list[str] = []
    moves: list[str] = []
    comments: list[str] = []
    try:
        for node in game.mainline():
            fens.append(board.fen())
            moves.append(node.move.uci())
            comments.append(node.comment)
            board.push(node.move)
    except (AssertionError, ValueError):
        return None
    return fens, moves, comments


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
