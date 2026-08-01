"""Plan 003 Phase 1 — can the opponent's reply distribution represent a trap?

Plan 002 drew the opponent's replies from Stockfish's top five, so all probability
mass sat on near-best engine replies. A swindle is a move whose *natural human reply
loses*; that reply is a blunder, and a blunder is not in Stockfish's top five. So
`P(opponent falls for it)` was zero by construction for every trap, and `trap_value`
measured spread among good replies rather than the cost of a bad one.

This script was the falsification point for that diagnosis, and it fired: widening
the support left `trap_value` flat (ADR 004). The cause is that `trap_value` is a
difference between two leaf scores and is blind to how much probability the losing
reply carries.

It now doubles as Plan 004's probe for the two probability-weighted replacements,
`trap_ev` and `trap_mass`, reporting all three metrics side by side at a narrow and
a wide reply width. `trap_value` is retained as the baseline so the comparison is
direct rather than asserted.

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

# Plan 004's pre-registered pass condition, fixed before the measurement was taken.
# 1. The metric must not be flat: its median-normalised IQR must be at least this
#    multiple of `trap_value`'s. A metric that gives every position nearly the same
#    number cannot rank moves.
IQR_RATIO_REQUIRED = 5.0
# 2. The metric must respond to reply-support width, which is what `trap_value`
#    failed to do (ADR 004): its median must rise by at least this much from the
#    narrow to the wide width.
MEDIAN_RISE_REQUIRED = 0.50


def summarise(values: list[float]) -> dict[str, float]:
    """Distribution summary for one reply width."""
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    q1 = ordered[int(0.25 * (len(ordered) - 1))]
    q3 = ordered[int(0.75 * (len(ordered) - 1))]
    return {
        "n": len(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(ordered),
        "iqr": q3 - q1,
        "p90": ordered[int(0.9 * (len(ordered) - 1))],
        "max": ordered[-1],
        "material_fraction": sum(v >= MATERIAL_TRAP_VALUE for v in values) / len(values),
    }


def evaluate_metric(narrow: dict[str, float], wide: dict[str, float]) -> dict:
    """Dispersion and width-response for one metric, per Plan 004's criteria.

    Dispersion is the IQR normalised by the median so metrics on different scales
    compare fairly — `trap_mass` is a probability while `trap_ev` is a win-probability
    difference, and an unnormalised IQR would just reward the larger-valued metric.
    """
    wide_median = wide.get("median", 0.0)
    narrow_median = narrow.get("median", 0.0)
    dispersion = wide.get("iqr", 0.0) / wide_median if wide_median > 0 else 0.0
    if narrow_median > 0:
        median_rise = (wide_median - narrow_median) / narrow_median
    else:
        median_rise = float("inf") if wide_median > 0 else 0.0
    return {
        "narrow_median": narrow_median,
        "wide_median": wide_median,
        "dispersion": dispersion,
        "median_rise": median_rise,
    }


# Plan 004's pre-registered metrics, alongside the original. `trap_value` is kept so
# the comparison across the change stays direct rather than asserted.
METRICS = ("trap_value", "trap_ev", "trap_mass")


def best_traps(
    board: chess.Board,
    ctx: GameContext,
    *,
    engine: StockfishEngine,
    opponent: StockfishNoise,
    winprob: FittedWinProb,
    multipv: int,
    top_k: int,
    depth: int,
) -> dict[str, float] | None:
    """Largest value of each trap metric among the candidate moves in one position.

    The maximum, not the mean: the question is whether *some* move in the position
    is a representable trap, which is what a swindle-finder would surface. Each
    metric maximises independently, since they may favour different moves.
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
    return {
        metric: max(getattr(item, metric) for item in ranked) for metric in METRICS
    }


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
    # metric -> width -> per-position maxima
    collected: dict[str, dict[str, list[float]]] = {
        metric: {name: [] for name in widths} for metric in METRICS
    }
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
                values = best_traps(
                    board,
                    ctx,
                    engine=engine,
                    opponent=opponent,
                    winprob=winprob,
                    multipv=args.multipv,
                    top_k=width,
                    depth=args.depth,
                )
                if values is not None:
                    for metric in METRICS:
                        collected[metric][name].append(values[metric])
                    per_width[name] = values["trap_value"]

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

    stats = {
        metric: {name: summarise(values) for name, values in by_width.items()}
        for metric, by_width in collected.items()
    }

    print("\nTRAP REPRESENTABILITY — max value per escape position")
    header = (
        f"{'metric':<12}{'width':<8}{'n':>5}{'mean':>9}"
        f"{'median':>9}{'IQR':>9}{'p90':>9}{'max':>9}"
    )
    print(header)
    for metric in METRICS:
        for name, width in widths.items():
            row_stats = stats[metric][name]
            if not row_stats.get("n"):
                continue
            print(
                f"{metric:<12}{f'{name} ({width})':<8}{row_stats['n']:>5}"
                f"{row_stats['mean']:>9.4f}{row_stats['median']:>9.4f}"
                f"{row_stats['iqr']:>9.4f}{row_stats['p90']:>9.4f}"
                f"{row_stats['max']:>9.4f}"
            )

    verdicts = {
        metric: evaluate_metric(stats[metric]["narrow"], stats[metric]["wide"])
        for metric in METRICS
    }

    print("\nPRE-REGISTERED CRITERIA (Plan 004)")
    print(f"  1. normalised IQR >= {IQR_RATIO_REQUIRED}x that of trap_value")
    print(f"  2. median rises >= {MEDIAN_RISE_REQUIRED:.0%} from narrow to wide width")
    baseline_dispersion = verdicts["trap_value"]["dispersion"]
    for metric in METRICS:
        verdict = verdicts[metric]
        ratio = (
            verdict["dispersion"] / baseline_dispersion
            if baseline_dispersion > 0
            else float("inf")
            if verdict["dispersion"] > 0
            else 0.0
        )
        verdict["dispersion_ratio"] = ratio
        if metric == "trap_value":
            print(
                f"  {metric:<12} dispersion {verdict['dispersion']:.3f} (baseline)   "
                f"median rise {verdict['median_rise']:+7.1%}"
            )
            continue
        not_flat = ratio >= IQR_RATIO_REQUIRED
        responds = verdict["median_rise"] >= MEDIAN_RISE_REQUIRED
        verdict["not_flat"] = not_flat
        verdict["responds_to_width"] = responds
        verdict["passed"] = not_flat and responds
        print(
            f"  {metric:<12} dispersion {verdict['dispersion']:.3f} "
            f"({ratio:.1f}x) {'OK ' if not_flat else 'FAIL'}  "
            f"median rise {verdict['median_rise']:+7.1%} "
            f"{'OK ' if responds else 'FAIL'}  "
            f"-> {'PASS' if verdict['passed'] else 'FAIL'}"
        )

    passed = any(verdicts[metric].get("passed") for metric in METRICS if metric != "trap_value")
    print(f"\nPLAN 004: {'PASS' if passed else 'FAIL'}")
    if not passed:
        print(
            "  The trap metric is not the cause either. Remaining candidates are\n"
            "  scoring.py's ranking objective and the win-probability curve.\n"
            "  Write an ADR and re-diagnose; do not try a third metric variant here."
        )

    improved = sum(
        pair["wide"] > pair["narrow"] + 1e-9 for pair in paired
    ) / len(paired) if paired else 0.0

    summary = {
        "n": frame.height,
        "depth": args.depth,
        "multipv": args.multipv,
        "widths": widths,
        "material_trap_value": MATERIAL_TRAP_VALUE,
        "required_material_fraction": REQUIRED_MATERIAL_FRACTION,
        "iqr_ratio_required": IQR_RATIO_REQUIRED,
        "median_rise_required": MEDIAN_RISE_REQUIRED,
        "stats": stats,
        "verdicts": verdicts,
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
