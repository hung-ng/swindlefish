"""Plan 003 Phase 1 — can the opponent's reply distribution represent a trap?

Plan 002 drew the opponent's replies from Stockfish's top five, so all probability
mass sat on near-best engine replies. A swindle is a move whose *natural human reply
loses*; that reply is a blunder, and a blunder is not in Stockfish's top five. So
`P(opponent falls for it)` was zero by construction for every trap, and `trap_value`
measured spread among good replies rather than the cost of a bad one.

This script is the falsification point for that diagnosis. It scores known escape
positions at a narrow and a wide reply width and compares the resulting `trap_value`
distributions. If widening does not move `trap_value`, the diagnosis is wrong, the
cause lies in `scoring.py` or the curve, and the remaining phases must not run.

It is deliberately cheap — minutes, not the ~13h of the full gate — because an
expensive run should never be the thing that discovers a blunt instrument.

Usage:
    uv run python scripts/trap_support.py --limit 50
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import chess
import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import DEFAULT_DEPTH, DEFAULT_MULTIPV, StockfishEngine
from swindlefish.opponent import StockfishNoise
from swindlefish.scoring import GameContext, rank_moves
from swindlefish.winprob.model import FittedWinProb

# "Materially nonzero" for a win-probability difference. trap_value is measured in
# expected-score units, so this is 5 percentage points of human result riding on
# which reply the opponent picks.
MATERIAL_TRAP_VALUE = 0.05

# The fraction of escapes that must clear MATERIAL_TRAP_VALUE at the wide width for
# traps to count as representable.
REQUIRED_MATERIAL_FRACTION = 0.20


def summarise(values: list[float]) -> dict[str, float]:
    """Distribution summary for one reply width."""
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    return {
        "n": len(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(ordered),
        "p90": ordered[int(0.9 * (len(ordered) - 1))],
        "max": ordered[-1],
        "material_fraction": sum(v >= MATERIAL_TRAP_VALUE for v in values) / len(values),
    }


def best_trap_value(
    board: chess.Board,
    ctx: GameContext,
    *,
    engine: StockfishEngine,
    opponent: StockfishNoise,
    winprob: FittedWinProb,
    multipv: int,
    top_k: int,
    depth: int,
) -> float | None:
    """Largest `trap_value` among the candidate moves in one position.

    The maximum, not the mean: the question is whether *some* move in the position
    is a representable trap, which is what a swindle-finder would surface.
    """
    ranked = rank_moves(
        board,
        ctx,
        engine=engine,
        opponent=opponent,
        winprob=winprob,
        multipv=multipv,
        top_k=top_k,
        depth=depth,
    )
    if not ranked:
        return None
    return max(item.trap_value for item in ranked)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/swindles.parquet")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--multipv", type=int, default=DEFAULT_MULTIPV)
    parser.add_argument("--narrow", type=int, default=5, help="Plan 002 reply width")
    parser.add_argument("--wide", type=int, default=20, help="Plan 003 reply width")
    parser.add_argument("--out", default="data/trap_support.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/sample_swindles.py first")

    frame = pl.read_parquet(path).filter(pl.col("group") == "escape").head(args.limit)
    if frame.height == 0:
        raise SystemExit("no escape positions found")

    print(
        f"{frame.height} escapes, reply width {args.narrow} vs {args.wide}, "
        f"depth {args.depth}",
        file=sys.stderr,
    )

    winprob = FittedWinProb.load()
    widths = {"narrow": args.narrow, "wide": args.wide}
    trap_values: dict[str, list[float]] = {name: [] for name in widths}
    paired: list[dict[str, float]] = []
    started = time.monotonic()

    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        for index, row in enumerate(frame.iter_rows(named=True), start=1):
            board = chess.Board(row["fen"])
            ctx = GameContext(
                stm_rating=row["stm_rating"],
                opp_rating=row["opp_rating"],
                stm_clock=row["stm_clock"],
                opp_clock=row["opp_clock"],
                base_seconds=row["base_seconds"],
                increment=row["increment"],
                ply=row.get("ply", 0),
            )
            opponent = StockfishNoise(
                engine=engine,
                base_seconds=row["base_seconds"],
                increment=row["increment"],
                depth=args.depth,
            )

            per_width: dict[str, float] = {}
            for name, width in widths.items():
                value = best_trap_value(
                    board,
                    ctx,
                    engine=engine,
                    opponent=opponent,
                    winprob=winprob,
                    multipv=args.multipv,
                    top_k=width,
                    depth=args.depth,
                )
                if value is not None:
                    trap_values[name].append(value)
                    per_width[name] = value

            if len(per_width) == len(widths):
                paired.append(per_width)

            if index % 5 == 0:
                rate = index / (time.monotonic() - started)
                remaining = (frame.height - index) / rate if rate else 0.0
                print(
                    f"  {index}/{frame.height} ({rate:.2f}/s, "
                    f"~{remaining / 60:.0f} min left)",
                    file=sys.stderr,
                )

    stats = {name: summarise(values) for name, values in trap_values.items()}

    print("\nTRAP REPRESENTABILITY — max trap_value per escape position")
    print(f"{'width':<10}{'n':>5}{'mean':>9}{'median':>9}{'p90':>9}{'max':>9}{'>=0.05':>9}")
    for name, width in widths.items():
        row_stats = stats[name]
        if not row_stats.get("n"):
            continue
        print(
            f"{f'{name} ({width})':<10}{row_stats['n']:>5}"
            f"{row_stats['mean']:>9.4f}{row_stats['median']:>9.4f}"
            f"{row_stats['p90']:>9.4f}{row_stats['max']:>9.4f}"
            f"{row_stats['material_fraction']:>8.1%}"
        )

    # The pass condition is two-sided on purpose: the wide width must show real
    # traps, and the narrow width must not. A narrow width that already shows them
    # would mean the support was never the binding constraint.
    wide_stats = stats["wide"]
    narrow_stats = stats["narrow"]
    wide_material = wide_stats.get("material_fraction", 0.0)
    narrow_material = narrow_stats.get("material_fraction", 0.0)
    improved = sum(
        pair["wide"] > pair["narrow"] + 1e-9 for pair in paired
    ) / len(paired) if paired else 0.0

    print(f"\n  positions where widening raised trap_value: {improved:.1%}")

    passed = wide_material >= REQUIRED_MATERIAL_FRACTION and wide_material > narrow_material
    print(
        f"\nPHASE 1: {'PASS' if passed else 'FAIL'} "
        f"(wide {wide_material:.1%} >= {REQUIRED_MATERIAL_FRACTION:.0%} "
        f"and > narrow {narrow_material:.1%})"
    )
    if not passed:
        print(
            "  The support diagnosis is wrong. Cause lies in scoring.py or the "
            "curve.\n  Write an ADR and stop; do not run Phases 2-4."
        )

    summary = {
        "n": frame.height,
        "depth": args.depth,
        "multipv": args.multipv,
        "widths": widths,
        "material_trap_value": MATERIAL_TRAP_VALUE,
        "required_material_fraction": REQUIRED_MATERIAL_FRACTION,
        "stats": stats,
        "improved_fraction": improved,
        "passed": passed,
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
