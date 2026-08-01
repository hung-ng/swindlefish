"""Plan 005 — is the practical score a property of the position or of the move?

The re-run gate produced two numbers that are hard to hold together. Practical score
separates escapes from controls at AUC 0.820 in scramble (0.582 comfortable), with
Stockfish's evaluation uninformative in both, yet the top-three margin is +1.0pp and
+0.3pp. A measure that strong ought to identify better moves. It does not.

Both can be true only if the score tracks a property of the **position** rather than
a difference between the **moves** in it: if every candidate in a scramble position
scores similarly high, the score predicts the outcome and leaves the ranking alone.

`validate_scoring.py` keeps only `ranked[0].practical_score`, one number per
position, so it cannot tell those apart. This keeps the full per-candidate vector and
splits the variance:

    score[i][j] = mean_i + (score[i][j] - mean_i)
                  between        within

Reported per regime: between-position AUC (the "is this position swindleable" signal),
within-position spread (the headroom the ranking has), and centred AUC (whether
escape positions offer more *choice*, independent of being generally better).

Hypotheses are pre-registered in docs/plans/005-auc-paradox-decomposition.md and are
not adjusted after seeing output.

Usage:
    uv run python scripts/decompose_score.py --regime primary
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
from swindlefish.delta import pressure
from swindlefish.engines.stockfish import DEFAULT_MULTIPV, StockfishEngine
from swindlefish.opponent import DEFAULT_TOP_K, StockfishNoise
from swindlefish.scoring import GameContext, rank_moves
from swindlefish.winprob.model import FittedWinProb

sys.path.insert(0, str(Path(__file__).parent))
from validate_scoring import (  # noqa: E402
    DEFAULT_FIT_PATH,
    auc,
    limit_per_group,
    load_temperature_params,
    select,
)

# Pre-registered decision boundary for "there is real within-position signal".
CENTRED_AUC_THRESHOLD = 0.55
# How close between-position AUC must sit to the whole-score AUC to count as
# reproducing it.
REPRODUCES_WITHIN = 0.03

CLOCK_BUCKETS = ((0.0, 0.1), (0.1, 0.3), (0.3, 0.5), (0.5, 1.0), (1.0, float("inf")))


def summarise(values: list[float]) -> dict[str, float]:
    if not values:
        return {"n": 0}
    return {
        "n": len(values),
        "mean": statistics.fmean(values),
        "median": statistics.median(values),
        "sd": statistics.pstdev(values) if len(values) > 1 else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/swindles.parquet")
    parser.add_argument("--regime", choices=("primary", "secondary"), default="primary")
    parser.add_argument("--multipv", type=int, default=DEFAULT_MULTIPV)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--depth", type=int, default=12)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--fit", default=DEFAULT_FIT_PATH)
    parser.add_argument("--out", default="data/score_decomposition.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/sample_swindles.py first")

    frame = limit_per_group(select(pl.read_parquet(path), args.regime), args.limit)
    if frame.height == 0:
        raise SystemExit(f"no positions match the {args.regime} regime")

    winprob = FittedWinProb.load()
    temperature_params = load_temperature_params(Path(args.fit))
    print(f"{args.regime}: {frame.height} positions", file=sys.stderr)
    print(f"temperature: {temperature_params}", file=sys.stderr)

    # Per group: the position mean, the spread statistics, and the max the gate uses.
    means: dict[str, list[float]] = {"escape": [], "control": []}
    spreads: dict[str, list[float]] = {"escape": [], "control": []}
    ranges: dict[str, list[float]] = {"escape": [], "control": []}
    maxima: dict[str, list[float]] = {"escape": [], "control": []}
    candidate_counts: dict[str, list[float]] = {"escape": [], "control": []}
    legal_counts: dict[str, list[float]] = {"escape": [], "control": []}
    by_clock: dict[str, list[float]] = {}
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
                **temperature_params,
            )
            ranked = rank_moves(
                board,
                ctx,
                engine=engine,
                opponent=opponent,
                winprob=winprob,
                multipv=args.multipv,
                top_k=args.top_k,
                depth=args.depth,
            )
            if len(ranked) < 2:
                continue

            scores = [item.practical_score for item in ranked]
            group = row["group"]
            means[group].append(statistics.fmean(scores))
            spreads[group].append(statistics.pstdev(scores))
            ranges[group].append(max(scores) - min(scores))
            maxima[group].append(max(scores))
            candidate_counts[group].append(float(len(scores)))
            legal_counts[group].append(float(board.legal_moves.count()))

            resource = pressure(
                row["stm_clock"], row["base_seconds"], row["increment"]
            )
            for low, high in CLOCK_BUCKETS:
                if low <= resource < high:
                    by_clock.setdefault(f"{low}-{high}", []).append(
                        statistics.pstdev(scores)
                    )
                    break

            if index % 50 == 0:
                rate = index / (time.monotonic() - started)
                remaining = (frame.height - index) / rate if rate else 0.0
                print(
                    f"  {index}/{frame.height} ({rate:.2f}/s, "
                    f"~{remaining / 60:.0f} min left)",
                    file=sys.stderr,
                )

    whole_auc = auc(maxima["escape"], maxima["control"])
    between_auc = auc(means["escape"], means["control"])
    spread_auc = auc(spreads["escape"], spreads["control"])
    range_auc = auc(ranges["escape"], ranges["control"])
    centred_auc = max(spread_auc, range_auc)

    print(f"\nSCORE DECOMPOSITION ({args.regime})")
    print(f"  positions: {len(maxima['escape'])} escapes, {len(maxima['control'])} controls")
    print(f"  whole-score AUC (max, as the gate reports):  {whole_auc:.3f}")
    print(f"  between-position AUC (position mean):        {between_auc:.3f}")
    print(f"  centred AUC via within-position sd:          {spread_auc:.3f}")
    print(f"  centred AUC via within-position range:       {range_auc:.3f}")

    print("\n  within-position spread (sd of practical score across candidates):")
    for group in ("escape", "control"):
        stats = summarise(spreads[group])
        print(
            f"    {group:<9} mean {stats['mean']:.4f}  median {stats['median']:.4f}"
        )

    print("\n  candidate-count confound:")
    for group in ("escape", "control"):
        print(
            f"    {group:<9} scored candidates {statistics.fmean(candidate_counts[group]):.2f}"
            f"   legal moves {statistics.fmean(legal_counts[group]):.1f}"
        )

    print("\n  within-position spread by remaining time resource:")
    for name in sorted(by_clock, key=lambda k: float(k.split("-")[0])):
        values = by_clock[name]
        print(f"    {name:<12} n={len(values):>4}  mean sd {statistics.fmean(values):.4f}")

    # H1 and H2 were written as alternatives; they are not mutually exclusive. A
    # position-level signal can dominate while a smaller move-level one sits on top,
    # which is what the scramble regime shows. Report both axes rather than
    # collapsing them into one label.
    reproduces = abs(between_auc - whole_auc) <= REPRODUCES_WITHIN
    has_within = centred_auc >= CENTRED_AUC_THRESHOLD
    if reproduces and has_within:
        verdict = (
            "H1+H2 — position-level signal dominates, real move-level signal on top"
        )
    elif reproduces:
        verdict = "H1 — signal is between-position; ranking is the wrong objective"
    elif has_within:
        verdict = "H2 — real within-position signal, suppressed; flatten T next"
    else:
        verdict = "H3 — neither; audit the AUC itself before building on it"
    print(f"\nVERDICT: {verdict}")
    print(f"  between reproduces whole (<={REPRODUCES_WITHIN}): {reproduces} "
          f"(gap {abs(between_auc - whole_auc):.3f})")
    print(f"  centred AUC >= {CENTRED_AUC_THRESHOLD}: {has_within} ({centred_auc:.3f})")

    summary = {
        "regime": args.regime,
        "n_escape": len(maxima["escape"]),
        "n_control": len(maxima["control"]),
        "temperature": temperature_params,
        "auc_whole": whole_auc,
        "auc_between": between_auc,
        "auc_centred_sd": spread_auc,
        "auc_centred_range": range_auc,
        "spread": {group: summarise(spreads[group]) for group in spreads},
        "candidates": {
            group: statistics.fmean(candidate_counts[group]) for group in candidate_counts
        },
        "legal_moves": {
            group: statistics.fmean(legal_counts[group]) for group in legal_counts
        },
        "spread_by_clock": {
            name: statistics.fmean(values) for name, values in by_clock.items()
        },
        "verdict": verdict,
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
