"""Measure whether played escape moves reach the practical scoring candidate set."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import chess
import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import DEFAULT_DEPTH, StockfishEngine

CHECK_WIDTHS = (1, 3, 5, 10, 20)


def coverage_at_width(found_at: list[int | None], width: int) -> float:
    """Fraction of ranks present at or above ``width``."""
    if not found_at:
        return 0.0
    hits = sum(rank is not None and rank <= width for rank in found_at)
    return hits / len(found_at)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/swindles.parquet")
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--out", default="data/candidate_coverage.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/sample_swindles.py first")

    frame = pl.read_parquet(path).filter(pl.col("group") == "escape").head(args.limit)
    print(f"checking {frame.height} escape positions at depth {args.depth}", file=sys.stderr)

    found_at: list[int | None] = []
    started = time.monotonic()
    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        for index, row in enumerate(frame.iter_rows(named=True), start=1):
            board = chess.Board(row["fen"])
            played = chess.Move.from_uci(row["played_uci"])
            candidates = engine.candidates(
                board, multipv=max(CHECK_WIDTHS), depth=args.depth
            )
            moves = [move for move, _ in candidates]
            found_at.append(moves.index(played) + 1 if played in moves else None)
            if index % 25 == 0:
                rate = index / (time.monotonic() - started)
                print(f"  {index}/{frame.height} ({rate:.1f}/s)", file=sys.stderr)

    summary: dict[str, object] = {
        "n": len(found_at),
        "depth": args.depth,
        "coverage": {},
    }
    print("CANDIDATE COVERAGE — played escape move in Stockfish top-N")
    coverage = summary["coverage"]
    assert isinstance(coverage, dict)
    for width in CHECK_WIDTHS:
        fraction = coverage_at_width(found_at, width)
        coverage[str(width)] = fraction
        print(f"  top-{width:<3} {fraction:>7.1%}")

    default_coverage = coverage_at_width(found_at, 5)
    if default_coverage >= 0.80:
        verdict = "multipv=5 is sufficient"
    elif default_coverage >= 0.50:
        verdict = "widen to multipv=10 before validation"
    else:
        verdict = "candidate generation dominates; widen before validation"
    summary["verdict"] = verdict
    print(f"VERDICT: {verdict} ({default_coverage:.1%} top-5 coverage)")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
