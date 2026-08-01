"""Plan 003 Phase 3 — Test 0: is the reply distribution calibrated?

`design.md` §7 puts this test first because a miscalibrated `P(reply)` makes the
expected-score weighted sum meaningless, and every later result becomes a debug of
the wrong component. Plan 002 listed it and its run never reported it; Plan 003
scheduled it and stopped before reaching it. This closes that debt.

**The question.** When the model says a move has probability 0.30, is it played
about 30% of the time? This is calibration, and it is distinct from accuracy — a
model that says 0.30 for every move and is right 30% of the time overall is
perfectly calibrated and useless, which is why sharpness is reported alongside.

Predictions are bucketed by predicted probability; each bucket reports the observed
frequency of the move actually being played. **Expected calibration error** is the
frequency-weighted mean gap between the two, so a bucket holding most of the
predictions dominates it.

Reported separately for comfortable and scramble clocks, because the scramble regime
is where `temperature()` does most of its work and where Plan 001 Phase 4 found the
Maia clock proxy fails.

Usage:
    uv run python scripts/calibrate_replies.py --limit 4000
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.delta import pressure
from swindlefish.engines.stockfish import DEFAULT_DEPTH, StockfishEngine
from swindlefish.opponent import (
    BASE_TEMPERATURE_CP,
    DEFAULT_TOP_K,
    RATING_SLOPE,
    SCRAMBLE_GAIN,
    softmax_over_losses,
    temperature,
)

sys.path.insert(0, str(Path(__file__).parent))
# Shares the engine-bound stage with the fit, so a warm cache serves both.
from fit_temperature import collect  # noqa: E402

BUCKETS = (0.0, 0.02, 0.05, 0.10, 0.20, 0.35, 0.50, 0.70, 1.0)

# Plan 002's slicing thresholds, reused so this measurement lines up with the gate.
COMFORTABLE_MIN_PRESSURE = 0.5
SCRAMBLE_MAX_PRESSURE = 0.1


def bucket_index(probability: float) -> int:
    for index in range(len(BUCKETS) - 1):
        if BUCKETS[index] <= probability < BUCKETS[index + 1]:
            return index
    return len(BUCKETS) - 2


def calibrate(rows: list[dict], params: dict) -> dict:
    """Bucket every predicted reply probability against whether it was played."""
    totals = [0.0] * (len(BUCKETS) - 1)
    played = [0.0] * (len(BUCKETS) - 1)
    counts = [0] * (len(BUCKETS) - 1)

    for row in rows:
        temp = temperature(
            row["rating"],
            row["clock"],
            row["base_seconds"],
            row["increment"],
            base_cp=params["base_cp"],
            rating_slope=params["rating_slope"],
            scramble_gain=params["scramble_gain"],
        )
        distribution = softmax_over_losses(
            dict(enumerate(row["losses"])), temperature=temp
        )
        # Every modelled reply is a prediction, not just the one that was played:
        # a model claiming 0.6 for a move nobody plays is miscalibrated too.
        for index, probability in distribution.items():
            slot = bucket_index(probability)
            totals[slot] += probability
            counts[slot] += 1
            if index == row["played_index"]:
                played[slot] += 1.0

    buckets = []
    total_count = sum(counts) or 1
    error = 0.0
    for slot in range(len(BUCKETS) - 1):
        if counts[slot] == 0:
            continue
        predicted = totals[slot] / counts[slot]
        observed = played[slot] / counts[slot]
        weight = counts[slot] / total_count
        error += weight * abs(predicted - observed)
        buckets.append(
            {
                "low": BUCKETS[slot],
                "high": BUCKETS[slot + 1],
                "n": counts[slot],
                "predicted": predicted,
                "observed": observed,
            }
        )
    return {"buckets": buckets, "expected_calibration_error": error, "n": sum(counts)}


def report(name: str, result: dict) -> None:
    print(f"\n  {name}  (n={result['n']:,} predictions)")
    print(f"    {'range':<14}{'n':>8}{'predicted':>11}{'observed':>10}{'gap':>9}")
    for bucket in result["buckets"]:
        gap = bucket["observed"] - bucket["predicted"]
        span = f"{bucket['low']:.2f}-{bucket['high']:.2f}"
        print(
            f"    {span:<14}{bucket['n']:>8,}"
            f"{bucket['predicted']:>11.3f}{bucket['observed']:>10.3f}{gap:>+9.3f}"
        )
    print(f"    expected calibration error: {result['expected_calibration_error']:.4f}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/moves.parquet")
    parser.add_argument("--fit", default="data/temperature_fit.json")
    parser.add_argument("--limit", type=int, default=4000)
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--out", default="data/reply_calibration.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/extract_moves.py first")

    fitted = {
        "base_cp": BASE_TEMPERATURE_CP,
        "rating_slope": RATING_SLOPE,
        "scramble_gain": SCRAMBLE_GAIN,
    }
    fit_path = Path(args.fit)
    if fit_path.exists():
        stored = json.loads(fit_path.read_text())["fitted"]
        fitted = {key: stored[key] for key in fitted}
        print(f"using fitted parameters from {fit_path}: {fitted}", file=sys.stderr)
    else:
        print(f"{fit_path} not found — using hand-set parameters", file=sys.stderr)

    frame = pl.read_parquet(path).filter(pl.col("base_seconds") > 0)
    if args.limit:
        frame = frame.head(args.limit)

    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        rows = collect(frame, engine, args.depth, args.top_k)

    if not rows:
        raise SystemExit("no positions produced candidates")

    for row in rows:
        row["pressure"] = pressure(
            row["clock"], row["base_seconds"], row["increment"]
        )

    comfortable = [r for r in rows if r["pressure"] > COMFORTABLE_MIN_PRESSURE]
    scramble = [r for r in rows if r["pressure"] < SCRAMBLE_MAX_PRESSURE]

    results = {
        "all": calibrate(rows, fitted),
        "comfortable": calibrate(comfortable, fitted),
        "scramble": calibrate(scramble, fitted),
    }
    baseline = calibrate(
        rows,
        {
            "base_cp": BASE_TEMPERATURE_CP,
            "rating_slope": RATING_SLOPE,
            "scramble_gain": SCRAMBLE_GAIN,
        },
    )

    print("TEST 0 — reply-distribution calibration")
    for name in ("all", "comfortable", "scramble"):
        report(name, results[name])
    print(
        f"\n  hand-set baseline ECE (all): "
        f"{baseline['expected_calibration_error']:.4f}"
    )
    print(
        f"  fitted ECE (all):            "
        f"{results['all']['expected_calibration_error']:.4f}"
    )

    summary = {
        "n_positions": len(rows),
        "depth": args.depth,
        "top_k": args.top_k,
        "parameters": fitted,
        "results": results,
        "baseline_ece": baseline["expected_calibration_error"],
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"\nwritten to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
