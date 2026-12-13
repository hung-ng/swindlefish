"""Curve v4: extract whole analysed games from spread-out windows of a Lichess month.

Writes one row per game with per-ply list columns (`swindlefish.data.games`). Every
eligible game in each window is kept; `--per-window-cap` only bounds a runaway.

Phases pick disjoint window sets of the same month: with 32 windows the spacing is
about 1 GB and a window reads 15 MB, so phases 1/16 apart never overlap. Train,
validation and test take different phases, and `site` is unique across files, so
the split is by game.

Usage:
    uv run python research/scripts/extract_games.py --month 2026-03 --phase 0.125 \
        --out data/games_v4/2026-03_p0125.parquet
"""

from __future__ import annotations

import argparse
import json
import resource
import sys
import time
from collections import Counter
from pathlib import Path

import polars as pl

from swindlefish.data.games import GameRecord, extract_game
from swindlefish.data.windows import MAX_WORKERS, open_windows

MONTH_SOURCE_TEMPLATE = (
    "https://database.lichess.org/standard/lichess_db_standard_rated_{month}.pgn.zst"
)
MAX_RSS_BYTES = 4 * 1024**3
# Python dicts of lists cost several times their frame size; flush to frames often.
FLUSH_GAMES = 2_000

SCHEMA = {
    "site": pl.String,
    "month": pl.String,
    "phase": pl.Float32,
    "white_elo": pl.Int16,
    "black_elo": pl.Int16,
    "base_seconds": pl.Int32,
    "increment": pl.Int16,
    "white_score": pl.Float32,
    "termination": pl.String,
    "white_title": pl.String,
    "black_title": pl.String,
    "moves": pl.List(pl.String),
    "eval_cp": pl.List(pl.Int32),
    "mate_in": pl.List(pl.Int16),
    "clock": pl.List(pl.Float32),
    "material": pl.List(pl.Int8),
    "legal_moves": pl.List(pl.Int16),
    "in_check": pl.List(pl.Boolean),
}


def to_row(record: GameRecord, month: str, phase: float) -> dict:
    return {
        "site": record.site,
        "month": month,
        "phase": phase,
        "white_elo": record.white_elo,
        "black_elo": record.black_elo,
        "base_seconds": record.base_seconds,
        "increment": record.increment,
        "white_score": record.white_score,
        "termination": record.termination,
        "white_title": record.white_title,
        "black_title": record.black_title,
        "moves": record.moves,
        "eval_cp": record.eval_cp,
        "mate_in": record.mate_in,
        "clock": record.clock,
        "material": record.material,
        "legal_moves": record.legal_moves,
        "in_check": record.in_check,
    }


def build(
    source: str, month: str, phase: float, windows: int, per_window_cap: int, out: Path
) -> dict:
    started = time.monotonic()
    rows: list[dict] = []
    frames: list[pl.DataFrame] = []
    seen = 0
    skips: Counter = Counter()
    window_stats = []
    for window in open_windows(
        source, n_windows=windows, workers=min(MAX_WORKERS, windows), phase=phase
    ):
        used = 0
        for game_text in window.games:
            if used >= per_window_cap:
                break
            seen += 1
            if "[%eval" not in game_text:
                skips["no_eval"] += 1
                continue
            record = extract_game(game_text)
            if record is None:
                skips["ineligible"] += 1
                continue
            rows.append(to_row(record, month, phase))
            used += 1
            if len(rows) >= FLUSH_GAMES:
                frames.append(pl.DataFrame(rows, schema=SCHEMA))
                rows.clear()
        window_stats.append(
            {
                "index": window.index,
                "offset": window.offset,
                "games": used,
                "decoded": len(window.games),
                "frames": window.frames,
            }
        )
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if rss > MAX_RSS_BYTES:
            raise SystemExit(f"resident memory {rss / 1024**3:.2f} GB above the cap")
        print(
            f"  window {window.index + 1}/{windows}: {used:,} games "
            f"({time.monotonic() - started:,.0f}s)",
            file=sys.stderr,
        )
    frames.append(pl.DataFrame(rows, schema=SCHEMA))
    table = pl.concat(frames)
    out.parent.mkdir(parents=True, exist_ok=True)
    table.write_parquet(out, compression="zstd")
    return {
        "month": month,
        "phase": phase,
        "source": source,
        "out": str(out),
        "games": table.height,
        "positions": int(table["moves"].list.len().sum()) if table.height else 0,
        "games_seen": seen,
        "skips": dict(skips),
        "seconds": time.monotonic() - started,
        "peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "windows": window_stats,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--month", required=True)
    parser.add_argument("--phase", type=float, required=True)
    parser.add_argument("--windows", type=int, default=32)
    parser.add_argument("--per-window-cap", type=int, default=20_000)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    source = MONTH_SOURCE_TEMPLATE.format(month=args.month)
    stats = build(source, args.month, args.phase, args.windows, args.per_window_cap, args.out)
    args.out.with_suffix(".extract.json").write_text(json.dumps(stats, indent=2))
    print(json.dumps({k: v for k, v in stats.items() if k != "windows"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
