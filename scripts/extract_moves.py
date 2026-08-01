"""Plan 001 Phase 4 — build the move-prediction dataset.

Phase 3's `positions.parquet` cannot answer Phase 4. Measuring Maia's rating shift
needs the **board position** and the **move the human actually played**, and neither
is in that dataset — `extract.py` deliberately skips board reconstruction because it
made Phase 3 an order of magnitude faster. So this is a second extraction path that
replays games through `python-chess` to recover FEN and move.

Two sampling decisions, both consequential:

**Ratings default to 1300-1700.** Maia ships networks at 1100-1900 only. Delta is
"the Maia rating that best matches this player's moves, minus their actual rating",
so a player at the edge of the range cannot show a large shift — a 1200 player with
Delta = -200 would need maia-1000, which does not exist, and the measurement would
silently read as -100. Restricting to 1300-1700 leaves +/-200 of headroom in both
directions, so the shift is measurable rather than censored.

That headroom argument is specific to comparing Maia networks. Fitting `T` has no
such constraint, and restricting the fit to 1300-1700 would extrapolate beyond the
data's support invisibly at gate time — so `--min-rating` / `--max-rating` widen it.

**Clock buckets are balanced, not proportional.** Positions under 10 seconds are
rare; streaming until a total count is reached would fill the dataset with
comfortable positions and leave the interesting bucket nearly empty. Each bucket is
filled to its own quota and games stop being sampled from once every bucket is full.

**Per-game contribution is capped.** Consecutive positions in one game share a
player, an opening and a skill level, so a bucket drawn from a few long games would
measure those games rather than the population. `MAX_PER_GAME_PER_BUCKET` bounds how
much any single game can contribute to any one bucket.

Usage:
    uv run python scripts/extract_moves.py --per-bucket 2000
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import chess
import chess.pgn
import polars as pl

from swindlefish.data.extract import parse_headers
from swindlefish.data.stream import iter_games

DEFAULT_SOURCE = "https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst"

# Headroom for a +/-200 shift inside Maia's 1100-1900 range.
MIN_RATING = 1300
MAX_RATING = 1700

# Positions from one game share a player, an opening and a skill level. Capping the
# per-game contribution keeps a bucket from being a measurement of a few long games.
MAX_PER_GAME_PER_BUCKET = 4

CLOCK_BUCKETS: list[tuple[str, float, float]] = [
    ("<10s", 0.0, 10.0),
    ("10-30s", 10.0, 30.0),
    ("30s-1m", 30.0, 60.0),
    ("1-2m", 60.0, 120.0),
    ("2-5m", 120.0, 300.0),
    (">5m", 300.0, float("inf")),
]

SCHEMA = {
    "fen": pl.Utf8,
    "move_uci": pl.Utf8,
    "stm_rating": pl.Int16,
    "opp_rating": pl.Int16,
    "stm_clock": pl.Float32,
    # `pressure()` needs the time control, not just the clock: a 20-second clock is
    # comfortable in a 60+0 bullet game and desperate in a 600+0 rapid one. Plan 001
    # Phase 4 did not record these because it only ever compared Maia networks, but
    # fitting `T` against the clock axis is impossible without them.
    "base_seconds": pl.Float32,
    "increment": pl.Float32,
    "ply": pl.Int16,
    "clock_bucket": pl.Utf8,
    "game_id": pl.Int32,
}


def clock_bucket(seconds: float) -> str | None:
    for name, low, high in CLOCK_BUCKETS:
        if low <= seconds < high:
            return name
    return None


def _clock_seconds(comment: str) -> float | None:
    """Seconds from a `[%clk H:MM:SS]` comment."""
    marker = comment.find("[%clk ")
    if marker == -1:
        return None
    try:
        stamp = comment[marker + 6 :].split("]")[0].strip()
        hours, minutes, seconds = stamp.split(":")
        return float(hours) * 3600 + float(minutes) * 60 + float(seconds)
    except (ValueError, IndexError):
        return None


def build(
    source: str,
    per_bucket: int,
    out_path: Path,
    seed: int,
    min_rating: int = MIN_RATING,
    max_rating: int = MAX_RATING,
) -> dict:
    """Stream games, replaying each to recover FEN and played move."""
    quotas = {name: per_bucket for name, _, _ in CLOCK_BUCKETS}
    filled: dict[str, int] = dict.fromkeys(quotas, 0)
    columns: dict[str, list] = {name: [] for name in SCHEMA}

    games_seen = 0
    games_used = 0
    started = time.monotonic()

    for game_text in iter_games(source):
        games_seen += 1

        headers = parse_headers(game_text)
        try:
            white_elo = int(headers["WhiteElo"])
            black_elo = int(headers["BlackElo"])
        except (KeyError, ValueError):
            continue

        # Both players in range: either side may be the one to move.
        if not (min_rating <= white_elo <= max_rating):
            continue
        if not (min_rating <= black_elo <= max_rating):
            continue
        if "%clk" not in game_text:
            continue

        # Without a parseable time control there is no `pressure()`, so the row
        # cannot serve the fit it is being extracted for.
        parsed = _parse_time_control(headers.get("TimeControl", ""))
        if parsed is None:
            continue
        base, increment = parsed

        game = chess.pgn.read_game(io.StringIO(game_text))
        if game is None:
            continue

        board = game.board()
        last_clock = {chess.WHITE: base, chess.BLACK: base}
        used_this_game = False
        taken_here: dict[str, int] = dict.fromkeys(quotas, 0)

        for ply, node in enumerate(game.mainline()):
            mover = board.turn
            clock_now = last_clock[mover]

            if clock_now is not None:
                bucket = clock_bucket(clock_now)
                if (
                    bucket is not None
                    and filled[bucket] < quotas[bucket]
                    and taken_here[bucket] < MAX_PER_GAME_PER_BUCKET
                ):
                    columns["fen"].append(board.fen())
                    columns["move_uci"].append(node.move.uci())
                    columns["stm_rating"].append(white_elo if mover else black_elo)
                    columns["opp_rating"].append(black_elo if mover else white_elo)
                    columns["stm_clock"].append(clock_now)
                    columns["base_seconds"].append(base)
                    columns["increment"].append(increment)
                    columns["ply"].append(ply)
                    columns["clock_bucket"].append(bucket)
                    columns["game_id"].append(games_used + 1)
                    filled[bucket] += 1
                    taken_here[bucket] += 1
                    used_this_game = True

            remaining = _clock_seconds(node.comment)
            if remaining is not None:
                last_clock[mover] = remaining
            board.push(node.move)

        if used_this_game:
            games_used += 1

        if all(filled[name] >= quotas[name] for name in quotas):
            break

        if games_seen % 20_000 == 0:
            done = sum(filled.values())
            total = sum(quotas.values())
            print(
                f"  {games_seen:,} games -> {done:,}/{total:,} positions  "
                + " ".join(f"{k}:{v}" for k, v in filled.items()),
                file=sys.stderr,
            )

    frame = pl.DataFrame(columns, schema=SCHEMA)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(out_path, compression="zstd")

    return {
        "positions": frame.height,
        "games_seen": games_seen,
        "games_used": games_used,
        "filled": filled,
        "bytes": out_path.stat().st_size,
        "seconds": time.monotonic() - started,
    }


def _parse_time_control(time_control: str) -> tuple[float, float] | None:
    """Return ``(base seconds, increment)`` from a ``"300+3"`` header."""
    if "+" not in time_control:
        return None
    base, _, increment = time_control.partition("+")
    try:
        return float(base), float(increment)
    except ValueError:
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--per-bucket", type=int, default=2000)
    parser.add_argument("--out", default="data/moves.parquet")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument(
        "--min-rating",
        type=int,
        default=MIN_RATING,
        help="widen past the Maia-headroom default when fitting rather than "
        "comparing Maia networks",
    )
    parser.add_argument("--max-rating", type=int, default=MAX_RATING)
    args = parser.parse_args()

    print(f"streaming from {args.source}", file=sys.stderr)
    print(
        f"ratings {args.min_rating}-{args.max_rating}, "
        f"{args.per_bucket:,} per clock bucket\n",
        file=sys.stderr,
    )

    stats = build(
        args.source,
        args.per_bucket,
        Path(args.out),
        args.seed,
        min_rating=args.min_rating,
        max_rating=args.max_rating,
    )

    print()
    print(f"  positions:  {stats['positions']:,}")
    print(f"  games used: {stats['games_used']:,} of {stats['games_seen']:,} streamed")
    print(f"  size:       {stats['bytes'] / 1e6:.1f} MB")
    print(f"  elapsed:    {stats['seconds'] / 60:.1f} min")
    print("\n  per bucket:")
    for name, _, _ in CLOCK_BUCKETS:
        print(f"    {name:<8} {stats['filled'][name]:,}")
    print(f"\n  written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
