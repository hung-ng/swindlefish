"""Plan 001 Phase 3 — build the fitting dataset.

Streams a Lichess dump and writes `positions.parquet`. Runs against the HTTP source
by default, so the 32.9 GB archive is never stored.

**On sample size.** The plan says "a full month (or several)". A full month is
~570M annotated positions, which is ~8.7 GB of parquet — against ~9.6 GB free on
this machine, and far more than the model needs. A 5-6 parameter logistic has
coefficients stable to ~0.007 by 1M positions; the extra 569M buy a third decimal
place on parameters whose calibration target is +/-3pp. The default here is 4M,
which is several times past the stability point while leaving the disk alone.

Raise `--limit-positions` if a later phase genuinely needs the tail. The streaming
design means that is a runtime decision, not a re-architecture.

Usage:
    uv run python research/scripts/extract_dataset.py --limit-positions 4000000
    uv run python research/scripts/extract_dataset.py --include-fen --out data/positions-v3.parquet

Plan 001 step 3 (curve v3) writes one parquet per month, 8 sampled plies per game:
    uv run python research/scripts/extract_dataset.py --months 2025-11 --out-dir data \
        --include-fen --check-fast-path --positions-per-game 8 --limit-games 83000
"""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
import shutil
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

import polars as pl

from swindlefish.data.extract import extract_positions, ineligible_reason, parse_headers
from swindlefish.data.schema import PositionRecord
from swindlefish.data.stream import iter_games
from swindlefish.data.windows import MAX_WORKERS, open_windows, window_caps

DEFAULT_SOURCE = "https://database.lichess.org/standard/lichess_db_standard_rated_2025-01.pgn.zst"
MONTH_SOURCE_TEMPLATE = (
    "https://database.lichess.org/standard/lichess_db_standard_rated_{month}.pgn.zst"
)
MONTH_OUT_NAME = "positions_v3_{month}.parquet"

# Per-month files are concatenated for the fit, and `split_by_game` holds out by
# `game_id`, so ids must not repeat across months. Month m of year y gets ids from
# ((y - 2000) * 12 + m) * 1,000,000 + 1; 2026-10 tops out at 323,000,000, inside
# Int32. A month that reaches 1,000,000 eligible games stops rather than overlap.
MONTH_GAME_ID_STRIDE = 1_000_000

# Plan 001 abort conditions.
MIN_FREE_DISK_BYTES = 20 * 1024**3
MAX_RSS_BYTES = 4 * 1024**3
RESOURCE_CHECK_EVERY_GAMES = 2_000

# Version 2 rows carry decision-time evals (ADR 022) and a termination column.
# Files without a `schema_version` column are version 1: each row's eval was the
# eval after the move about to be played. Readers select columns by name, so both
# versions load; only the version column says which alignment a file has.
DATASET_SCHEMA_VERSION = 2

BASE_SCHEMA = {
    # Written per row so the fit can hold out by game. Positions within a game are
    # strongly correlated, so splitting by position leaks the outcome across the
    # train/test boundary and inflates every metric. This column prevents that.
    "game_id": pl.Int32,
    "eval_cp": pl.Int32,
    "is_mate": pl.Int8,
    "stm_rating": pl.Int16,
    "opp_rating": pl.Int16,
    "stm_clock": pl.Float32,
    "opp_clock": pl.Float32,
    "ply": pl.Int16,
    "base_seconds": pl.Int32,
    "increment": pl.Int16,
    "result": pl.Float32,
    "termination": pl.Utf8,
    "schema_version": pl.Int8,
}

REPLAY_SCHEMA = {
    **BASE_SCHEMA,
    "fen": pl.Utf8,
    "move_uci": pl.Utf8,
}


class ResourceLimitExceeded(RuntimeError):
    """Raised mid-stream when a Plan 001 abort condition trips."""


def _peak_rss_bytes() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux kilobytes.
    return int(peak if sys.platform == "darwin" else peak * 1024)


def month_game_id_offset(month: str) -> int:
    """`"2025-11"` -> 311,000,000. See `MONTH_GAME_ID_STRIDE`."""
    year, _, number = month.partition("-")
    return ((int(year) - 2000) * 12 + int(number)) * MONTH_GAME_ID_STRIDE


def sample_plies(
    records: list[PositionRecord], *, site: str, n: int, seed: int
) -> list[PositionRecord]:
    """Keep the `n` plies with the lowest `sha256(Site:ply:seed)`, in ply order.

    Plan 001 step 3. The hash makes the choice reproducible from the PGN alone and
    independent of stream order. Games with `n` or fewer eligible plies keep all.
    """
    if len(records) <= n:
        return records

    def key(record: PositionRecord) -> bytes:
        return hashlib.sha256(f"{site}:{record.ply}:{seed}".encode()).digest()

    kept = sorted(records, key=key)[:n]
    return sorted(kept, key=lambda record: record.ply)


def _without_replay(record: PositionRecord) -> PositionRecord:
    return replace(record, fen=None, move_uci=None)


def _parse_time_control(time_control: str) -> tuple[int, int] | None:
    """`"180+2"` -> `(180, 2)`. None when unparseable (correspondence games)."""
    if "+" not in time_control:
        return None
    base, _, increment = time_control.partition("+")
    try:
        return int(base), int(increment)
    except ValueError:
        return None


def build(
    source: str,
    limit_positions: int | None,
    out_path: Path,
    flush_every: int,
    *,
    include_fen: bool = False,
    limit_games: int | None = None,
    positions_per_game: int | None = None,
    sample_seed: int = 0,
    check_fast_path: bool = False,
    game_id_offset: int = 0,
    max_rss_bytes: int | None = None,
    min_free_disk_bytes: int | None = None,
    windows: int | None = None,
    window_phase: float = 0.5,
) -> dict:
    """Stream games and write the dataset to `out_path`.

    Rows accumulate in Python lists and are flushed to frames in chunks; the frames
    are concatenated and written once at the end, so one call holds one file's rows.

    Stops at `limit_positions` rows or `limit_games` eligible games, whichever comes
    first; None means no limit. `positions_per_game` turns on `sample_plies`.
    `check_fast_path` also runs the regex fast path on every game and compares it
    with the replay, field by field apart from FEN and move; it needs
    `include_fen`. `max_rss_bytes` and `min_free_disk_bytes` raise
    `ResourceLimitExceeded` when crossed, checked every 2,000 games.

    `windows` reads that many evenly spaced windows of the dump instead of its start
    (Plan 001 step 3, `swindlefish.data.windows`). It needs `limit_games`, which is
    split across the windows by `window_caps`; each window stops at its own share, so
    a window short of eligible games is recorded, not filled from its neighbours.
    """
    if check_fast_path and not include_fen:
        raise ValueError("check_fast_path compares against the replay; it needs include_fen")
    if windows is not None and limit_games is None:
        raise ValueError("windows splits limit_games across the windows; it needs limit_games")

    schema = REPLAY_SCHEMA if include_fen else BASE_SCHEMA
    columns: dict[str, list] = {name: [] for name in schema}
    frames: list[pl.DataFrame] = []

    positions = 0
    games_seen = 0
    games_used = 0
    skips: Counter = Counter()
    skipped_terminations: Counter = Counter()
    mismatches: Counter = Counter()
    mismatch_examples: list[str] = []
    games_checked = 0
    peak_rss = 0
    min_free_disk: int | None = None
    started = time.monotonic()
    disk_path = out_path.parent if out_path.parent.exists() else Path(".")

    def check_limits() -> None:
        nonlocal peak_rss, min_free_disk
        peak_rss = _peak_rss_bytes()
        free = shutil.disk_usage(disk_path).free
        min_free_disk = free if min_free_disk is None else min(min_free_disk, free)
        if max_rss_bytes is not None and peak_rss > max_rss_bytes:
            raise ResourceLimitExceeded(
                f"resident memory {peak_rss / 1024**3:.2f} GB above "
                f"{max_rss_bytes / 1024**3:.2f} GB"
            )
        if min_free_disk_bytes is not None and free < min_free_disk_bytes:
            raise ResourceLimitExceeded(f"free disk {free / 1024**3:.1f} GB below limit")

    def flush() -> None:
        if not columns["game_id"]:
            return
        frames.append(pl.DataFrame(columns, schema=schema))
        for values in columns.values():
            values.clear()

    def process(game_text: str) -> bool:
        """Extract one game into the column lists. True when the game was used."""
        nonlocal games_seen, games_used, games_checked, positions
        games_seen += 1
        if games_seen % RESOURCE_CHECK_EVERY_GAMES == 0:
            check_limits()

        records = extract_positions(game_text, include_fen=include_fen)
        if check_fast_path:
            fast = extract_positions(game_text)
            if records or fast:
                games_checked += 1
                if [_without_replay(r) for r in records] != fast:
                    mismatches["replay_rejected" if not records else "rows_differ"] += 1
                    if len(mismatch_examples) < 20:
                        mismatch_examples.append(parse_headers(game_text).get("Site", ""))

        if not records:
            if "[%eval" not in game_text:
                skips["no_eval"] += 1
            else:
                headers = parse_headers(game_text)
                reason = ineligible_reason(headers) or "no_rows"
                skips[reason] += 1
                if reason == "termination":
                    skipped_terminations[headers.get("Termination", "")] += 1
            return False

        parsed = _parse_time_control(records[0].time_control)
        if parsed is None:
            skips["time_control"] += 1
            return False
        base_seconds, increment = parsed

        games_used += 1
        if game_id_offset and games_used >= MONTH_GAME_ID_STRIDE:
            raise ResourceLimitExceeded("month reached 1,000,000 games; ids would overlap")
        game_id = game_id_offset + games_used

        if positions_per_game is not None:
            site = parse_headers(game_text).get("Site", "")
            records = sample_plies(records, site=site, n=positions_per_game, seed=sample_seed)

        for record in records:
            columns["game_id"].append(game_id)
            columns["eval_cp"].append(record.eval_scalar)
            columns["is_mate"].append(1 if record.mate_in is not None else 0)
            columns["stm_rating"].append(record.stm_rating)
            columns["opp_rating"].append(record.opp_rating)
            columns["stm_clock"].append(record.stm_clock)
            columns["opp_clock"].append(record.opp_clock)
            columns["ply"].append(record.ply)
            columns["base_seconds"].append(base_seconds)
            columns["increment"].append(increment)
            columns["result"].append(record.result)
            columns["termination"].append(record.termination)
            columns["schema_version"].append(DATASET_SCHEMA_VERSION)
            if include_fen:
                columns["fen"].append(record.fen)
                columns["move_uci"].append(record.move_uci)
            positions += 1

        if len(columns["game_id"]) >= flush_every:
            flush()

        if games_used % 20_000 == 0 and columns["game_id"]:
            elapsed = time.monotonic() - started
            rate = games_seen / elapsed if elapsed else 0
            print(
                f"  {games_seen:,} games -> {games_used:,} used, {positions:,} positions "
                f"({rate:,.0f} games/s, {elapsed:,.0f}s)",
                file=sys.stderr,
            )
        return True

    def reached_limits() -> bool:
        if limit_positions is not None and positions >= limit_positions:
            return True
        return limit_games is not None and games_used >= limit_games

    window_stats: list[dict] = []
    check_limits()
    if windows is None:
        for game_text in iter_games(source):
            if process(game_text) and reached_limits():
                break
    else:
        caps = window_caps(limit_games, windows)
        for window in open_windows(
            source, n_windows=windows, workers=min(MAX_WORKERS, windows), phase=window_phase
        ):
            cap = caps[window.index]
            seen_before, used_before = games_seen, games_used
            for game_text in window.games:
                if games_used - used_before >= cap:
                    break
                if limit_positions is not None and positions >= limit_positions:
                    break
                process(game_text)
            window_stats.append(
                {
                    "index": window.index,
                    "offset": window.offset,
                    "header_offset": window.header_offset,
                    "frames": window.frames,
                    "short": window.short,
                    "cap": cap,
                    "games_decoded": len(window.games),
                    "games_seen": games_seen - seen_before,
                    "games_used": games_used - used_before,
                    "bytes_fetched": window.bytes_fetched,
                    "seconds": window.seconds,
                }
            )
            print(
                f"  window {window.index + 1}/{windows}: {games_used - used_before:,}/{cap:,} "
                f"used of {len(window.games):,} decoded ({window.frames} frames)",
                file=sys.stderr,
            )

    flush()
    check_limits()

    if not frames:
        if windows is None:
            raise SystemExit("no positions extracted")
        # A windowed run records each window's shortfall in its stats; an empty file
        # keeps that record with the output instead of discarding it.
        frames.append(pl.DataFrame({name: [] for name in schema}, schema=schema))

    table = pl.concat(frames)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    table.write_parquet(out_path, compression="zstd")

    stats = {
        "positions": table.height,
        "games_seen": games_seen,
        "games_used": games_used,
        "bytes": out_path.stat().st_size,
        "seconds": time.monotonic() - started,
        "skips": dict(skips),
        "skipped_terminations": dict(skipped_terminations),
        "peak_rss_bytes": peak_rss,
        "min_free_disk_bytes": min_free_disk,
    }
    if windows is not None:
        stats["windows"] = window_stats
    if check_fast_path:
        stats["fast_path"] = {
            "games_checked": games_checked,
            "mismatches": dict(mismatches),
            "examples": mismatch_examples,
        }
    return stats


def build_months(
    months: list[str],
    *,
    source_template: str,
    out_dir: Path,
    out_name: str = MONTH_OUT_NAME,
    flush_every: int,
    **options,
) -> list[dict]:
    """One `build` per month, one parquet per month, run in sequence.

    Each call returns before the next starts, so at most one month's rows are in
    memory. Each month's stats go to a `.extract.json` sidecar beside its file.
    `options` pass through to `build`; `limit_positions` defaults to no limit.
    """
    options.setdefault("limit_positions", None)
    limit_positions = options.pop("limit_positions")
    results = []
    for month in months:
        source = source_template.format(month=month)
        out_path = out_dir / out_name.format(month=month)
        print(f"[{month}] streaming from {source}", file=sys.stderr)
        stats = build(
            source,
            limit_positions,
            out_path,
            flush_every,
            game_id_offset=month_game_id_offset(month),
            **options,
        )
        summary = {"month": month, "source": source, "out": str(out_path), **stats}
        out_path.with_suffix(".extract.json").write_text(json.dumps(summary, indent=2))
        print(json.dumps(summary, indent=2), file=sys.stderr)
        results.append(summary)
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=DEFAULT_SOURCE, help="URL or local .zst path")
    parser.add_argument(
        "--limit-positions",
        type=int,
        default=None,
        help="stop after this many rows (default 4,000,000 for --source, none for --months)",
    )
    parser.add_argument("--limit-games", type=int, default=None, help="stop after N eligible games")
    parser.add_argument("--out", default="data/positions.parquet")
    parser.add_argument("--flush-every", type=int, default=500_000)
    parser.add_argument(
        "--include-fen",
        action="store_true",
        help="replay with python-chess and include pre-move FEN and UCI move columns",
    )
    parser.add_argument(
        "--positions-per-game",
        type=int,
        default=None,
        help="keep the N plies with the lowest sha256(Site:ply:seed) per game (default: all)",
    )
    parser.add_argument("--sample-seed", type=int, default=0)
    parser.add_argument(
        "--check-fast-path",
        action="store_true",
        help="with --include-fen, compare every game's replay with the regex fast path",
    )
    parser.add_argument(
        "--months",
        default=None,
        help="comma-separated YYYY-MM; writes one parquet per month to --out-dir",
    )
    parser.add_argument("--source-template", default=MONTH_SOURCE_TEMPLATE)
    parser.add_argument("--out-dir", default="data")
    parser.add_argument("--out-name", default=MONTH_OUT_NAME)
    parser.add_argument("--max-rss-gb", type=float, default=MAX_RSS_BYTES / 1024**3)
    parser.add_argument("--min-free-disk-gb", type=float, default=MIN_FREE_DISK_BYTES / 1024**3)
    parser.add_argument(
        "--windows",
        type=int,
        default=None,
        help="read N evenly spaced windows instead of the dump's start (needs --limit-games)",
    )
    parser.add_argument(
        "--window-phase",
        type=float,
        default=0.5,
        help="window k starts at (k + phase) * size / N; 0.25 reads Plan 001 v3.1's fresh games",
    )
    args = parser.parse_args()

    options = dict(
        include_fen=args.include_fen,
        limit_games=args.limit_games,
        positions_per_game=args.positions_per_game,
        sample_seed=args.sample_seed,
        check_fast_path=args.check_fast_path,
        max_rss_bytes=int(args.max_rss_gb * 1024**3),
        min_free_disk_bytes=int(args.min_free_disk_gb * 1024**3),
        windows=args.windows,
        window_phase=args.window_phase,
    )

    try:
        if args.months:
            months = [m.strip() for m in args.months.split(",") if m.strip()]
            results = build_months(
                months,
                source_template=args.source_template,
                out_dir=Path(args.out_dir),
                out_name=args.out_name,
                flush_every=args.flush_every,
                limit_positions=args.limit_positions,
                **options,
            )
            mismatched = [r["month"] for r in results if r.get("fast_path", {}).get("mismatches")]
            if mismatched:
                print(f"FAST PATH MISMATCH in {', '.join(mismatched)}", file=sys.stderr)
                return 3
            return 0

        print(f"streaming from {args.source}", file=sys.stderr)
        limit = 4_000_000 if args.limit_positions is None else args.limit_positions
        stats = build(args.source, limit, Path(args.out), args.flush_every, **options)
    except ResourceLimitExceeded as exc:
        print(f"ABORT: {exc}", file=sys.stderr)
        return 2

    print()
    print(f"  positions:   {stats['positions']:,}")
    print(f"  games used:  {stats['games_used']:,} of {stats['games_seen']:,} streamed")
    print(f"  skips:       {stats['skips']}")
    print(f"  size:        {stats['bytes'] / 1e6:.1f} MB")
    print(f"  elapsed:     {stats['seconds'] / 60:.1f} min")
    print(f"  written to   {args.out}")
    if stats.get("fast_path", {}).get("mismatches"):
        print(f"  FAST PATH MISMATCH: {stats['fast_path']}")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
