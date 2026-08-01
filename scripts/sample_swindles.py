"""Sample lost positions that became escapes and matched lost-position controls."""

from __future__ import annotations

import argparse
import io
import sys
from pathlib import Path

import chess
import chess.pgn
import polars as pl

from swindlefish.data.extract import parse_headers
from swindlefish.data.stream import iter_games
from swindlefish.delta import pressure

DEFAULT_SOURCE = (
    "https://database.lichess.org/standard/"
    "lichess_db_standard_rated_2025-01.pgn.zst"
)
LOSING_THRESHOLD_CP = -400
PRIMARY_MIN_PRESSURE = 0.5
PRIMARY_MIN_CLOCK_SECONDS = 120.0
SECONDARY_MAX_PRESSURE = 0.1

_RESULT_TO_WHITE_SCORE = {"1-0": 1.0, "0-1": 0.0, "1/2-1/2": 0.5}


def _clock_seconds(comment: str) -> float | None:
    marker = comment.find("[%clk ")
    if marker == -1:
        return None
    try:
        stamp = comment[marker + 6 :].split("]", 1)[0].strip()
        hours, minutes, seconds = stamp.split(":")
        return float(hours) * 3600 + float(minutes) * 60 + float(seconds)
    except (ValueError, IndexError):
        return None


def _eval_cp(comment: str) -> int | None:
    marker = comment.find("[%eval ")
    if marker == -1:
        return None
    token = comment[marker + 7 :].split("]", 1)[0].strip()
    if token.startswith("#"):
        try:
            return 10_000 if int(token[1:]) > 0 else -10_000
        except ValueError:
            return None
    try:
        return round(float(token) * 100)
    except ValueError:
        return None


def _parse_time_control(time_control: str) -> tuple[float, float] | None:
    if "+" not in time_control:
        return None
    base, _, increment = time_control.partition("+")
    try:
        return float(base), float(increment)
    except ValueError:
        return None


def classify(game_text: str, *, min_rating: int, max_rating: int) -> list[dict]:
    """Extract pre-move lost positions and label their eventual game result."""
    headers = parse_headers(game_text)
    result_tag = headers.get("Result", "")
    if result_tag not in _RESULT_TO_WHITE_SCORE:
        return []
    white_score = _RESULT_TO_WHITE_SCORE[result_tag]

    try:
        white_elo = int(headers["WhiteElo"])
        black_elo = int(headers["BlackElo"])
    except (KeyError, ValueError):
        return []
    if not (min_rating <= white_elo <= max_rating):
        return []
    if not (min_rating <= black_elo <= max_rating):
        return []

    time_control = headers.get("TimeControl", "")
    parsed = _parse_time_control(time_control)
    if parsed is None:
        return []
    base_seconds, increment = parsed

    game = chess.pgn.read_game(io.StringIO(game_text))
    if game is None:
        return []

    board = game.board()
    last_clock = {chess.WHITE: base_seconds, chess.BLACK: base_seconds}
    position_eval_white = _eval_cp(game.comment)
    rows: list[dict] = []

    for ply, node in enumerate(game.mainline()):
        mover = board.turn

        # A node's annotations describe the position *after* its move. Therefore
        # the current pre-move position uses the previous node's eval, while the
        # current node supplies the move played from this FEN. Keeping those one
        # ply apart avoids selecting moves using their own post-move evaluation.
        if position_eval_white is not None:
            stm_eval = position_eval_white if mover == chess.WHITE else -position_eval_white
            stm_result = white_score if mover == chess.WHITE else 1.0 - white_score
            stm_clock = last_clock[mover]
            opp_clock = last_clock[not mover]
            if stm_eval <= LOSING_THRESHOLD_CP:
                rows.append(
                    {
                        "fen": board.fen(),
                        "played_uci": node.move.uci(),
                        "stm_rating": white_elo if mover == chess.WHITE else black_elo,
                        "opp_rating": black_elo if mover == chess.WHITE else white_elo,
                        "stm_clock": float(stm_clock),
                        "opp_clock": float(opp_clock),
                        "base_seconds": base_seconds,
                        "increment": increment,
                        "pressure": pressure(float(stm_clock), base_seconds, increment),
                        "eval_cp": stm_eval,
                        "group": "escape" if stm_result > 0.0 else "control",
                        "time_control": time_control,
                        "ply": ply,
                        "game_id": 0,
                    }
                )

        remaining = _clock_seconds(node.comment)
        if remaining is not None:
            last_clock[mover] = remaining
        position_eval_white = _eval_cp(node.comment)
        board.push(node.move)

    return rows


def matches_regime(row: dict, regime: str) -> bool:
    """Whether a sampled row belongs to the requested validation slice."""
    if regime == "all":
        return True
    if regime == "primary":
        return (
            row["pressure"] > PRIMARY_MIN_PRESSURE
            and row["stm_clock"] > PRIMARY_MIN_CLOCK_SECONDS
        )
    if regime == "secondary":
        return row["pressure"] < SECONDARY_MAX_PRESSURE
    raise ValueError(f"unknown regime {regime!r}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--limit", type=int, default=400, help="rows per group")
    parser.add_argument("--min-rating", type=int, default=1300)
    parser.add_argument("--max-rating", type=int, default=1700)
    parser.add_argument(
        "--regime", choices=("all", "primary", "secondary"), default="all"
    )
    parser.add_argument("--out", default="data/swindles.parquet")
    args = parser.parse_args()

    collected: dict[str, list[dict]] = {"escape": [], "control": []}
    games_seen = 0
    game_id = 0

    print(f"streaming from {args.source}", file=sys.stderr)
    for game_text in iter_games(args.source):
        games_seen += 1
        rows = classify(game_text, min_rating=args.min_rating, max_rating=args.max_rating)
        rows = [row for row in rows if matches_regime(row, args.regime)]
        if not rows:
            continue
        game_id += 1

        for group in ("escape", "control"):
            matching = [row for row in rows if row["group"] == group]
            if matching and len(collected[group]) < args.limit:
                row = matching[0]
                row["game_id"] = game_id
                collected[group].append(row)
                break

        if all(len(collected[group]) >= args.limit for group in collected):
            break
        if games_seen % 50_000 == 0:
            print(
                f"  {games_seen:,} games -> {len(collected['escape'])} escapes, "
                f"{len(collected['control'])} controls",
                file=sys.stderr,
            )

    rows = collected["escape"] + collected["control"]
    if not rows:
        raise SystemExit("no qualifying positions found")

    frame = pl.DataFrame(rows)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(out_path, compression="zstd")

    print(f"escapes: {len(collected['escape']):,}")
    print(f"controls: {len(collected['control']):,}")
    print(f"games streamed: {games_seen:,}")
    print(f"written to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
