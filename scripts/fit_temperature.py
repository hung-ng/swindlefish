"""Plan 003 Phase 2 — fit the softmax temperature on held-out human moves.

`temperature()` was hand-set in Plan 002 and never fitted. Plan 002 deferred the fit
deliberately (fitting a broken model would have been wasted work) but its own "done
when" criterion — *"`T` is fitted rather than guessed"* — went unmet, and the debt
came due once ADR 005 gave the pipeline a trap metric worth gating on.

**Method.** For each position, Stockfish's top-`k` centipawn losses define a softmax
over replies. `T` is fitted by maximising the log-likelihood of the move the human
*actually played*. The engine search does not depend on the parameters, so losses are
extracted once and the parameter grid is then scored in memory — the whole grid costs
one pass of Stockfish, not one pass per candidate parameter set.

**Held-out by game, not by position.** Consecutive positions in a game share a
player, an opening and a skill level. Splitting by position would put near-duplicates
on both sides and report a held-out score that is really a training score.

**Positions where the played move is outside the top `k` are kept**, scored at the
model's residual mass. Dropping them would select exactly the positions the model
already explains and inflate every likelihood reported here.

Usage:
    uv run python scripts/fit_temperature.py --limit 4000
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import chess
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

# Probability assigned to a played move that falls outside the modelled reply set.
# The model genuinely does not cover it; scoring it at zero would make the
# log-likelihood negative infinity and discard the position's information entirely.
OUT_OF_SET_FLOOR = 1e-4

# Wide enough that the optimum lands in the interior. A parameter selected at a grid
# edge is a statement about the grid, not about the data, so the edges are checked
# after every fit and the grid widened until the winner is interior.
BASE_GRID = (5.0, 10.0, 15.0, 20.0, 30.0, 40.0, 60.0, 90.0, 130.0, 180.0)
SLOPE_GRID = (0.0, 0.00025, 0.0005, 0.001, 0.002, 0.003, 0.005)
GAIN_GRID = (0.0, 0.05, 0.1, 0.25, 0.5, 1.0, 1.5, 2.5, 4.0)


def collect(
    frame: pl.DataFrame, engine: StockfishEngine, depth: int, top_k: int
) -> list[dict]:
    """Extract per-position centipawn losses and the played move's index.

    This is the only engine-bound stage. Everything downstream is arithmetic over
    what this returns, which is what makes a grid search affordable.
    """
    rows: list[dict] = []
    started = time.monotonic()
    for index, row in enumerate(frame.iter_rows(named=True), start=1):
        board = chess.Board(row["fen"])
        played = chess.Move.from_uci(row["move_uci"])
        candidates = engine.candidates(board, multipv=top_k, depth=depth)
        if not candidates:
            continue
        best = candidates[0][1].scalar
        losses = [float(best - score.scalar) for _, score in candidates]
        moves = [move for move, _ in candidates]
        rows.append(
            {
                "losses": losses,
                "played_index": moves.index(played) if played in moves else None,
                "rating": int(row["stm_rating"]),
                "clock": float(row["stm_clock"]),
                "base_seconds": float(row["base_seconds"]),
                "increment": float(row["increment"]),
                "game_id": int(row["game_id"]),
                "clock_bucket": row["clock_bucket"],
            }
        )
        if index % 200 == 0:
            rate = index / (time.monotonic() - started)
            remaining = (frame.height - index) / rate if rate else 0.0
            print(
                f"  {index}/{frame.height} ({rate:.1f}/s, ~{remaining / 60:.0f} min left)",
                file=sys.stderr,
            )
    return rows


def log_likelihood(
    rows: list[dict], base_cp: float, rating_slope: float, scramble_gain: float
) -> float:
    """Mean log-probability of the played move under one parameter set."""
    if not rows:
        return -math.inf
    total = 0.0
    for row in rows:
        temp = temperature(
            row["rating"],
            row["clock"],
            row["base_seconds"],
            row["increment"],
            base_cp=base_cp,
            rating_slope=rating_slope,
            scramble_gain=scramble_gain,
        )
        index = row["played_index"]
        if index is None:
            total += math.log(OUT_OF_SET_FLOOR)
            continue
        distribution = softmax_over_losses(
            dict(enumerate(row["losses"])), temperature=temp
        )
        total += math.log(max(distribution.get(index, 0.0), OUT_OF_SET_FLOOR))
    return total / len(rows)


def split_by_game(rows: list[dict], holdout: float) -> tuple[list[dict], list[dict]]:
    """Partition on game id so no game appears on both sides of the split."""
    game_ids = sorted({row["game_id"] for row in rows})
    cutoff = int(len(game_ids) * (1.0 - holdout))
    train_ids = set(game_ids[:cutoff])
    train = [row for row in rows if row["game_id"] in train_ids]
    test = [row for row in rows if row["game_id"] not in train_ids]
    return train, test


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/moves.parquet")
    parser.add_argument("--limit", type=int, default=4000)
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--holdout", type=float, default=0.3)
    parser.add_argument("--out", default="data/temperature_fit.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/extract_moves.py first")

    frame = pl.read_parquet(path)
    # `pressure()` is undefined without a real time control; 12 of 18,000 rows are
    # correspondence games recorded as 0+increment.
    frame = frame.filter(pl.col("base_seconds") > 0)
    if args.limit:
        frame = frame.head(args.limit)

    print(
        f"{frame.height} positions, depth {args.depth}, top-{args.top_k}",
        file=sys.stderr,
    )

    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        rows = collect(frame, engine, args.depth, args.top_k)

    if not rows:
        raise SystemExit("no positions produced candidates")

    train, test = split_by_game(rows, args.holdout)
    print(f"\n  train {len(train)} positions, held-out {len(test)}", file=sys.stderr)
    coverage = sum(row["played_index"] is not None for row in rows) / len(rows)
    print(f"  played move inside top-{args.top_k}: {coverage:.1%}\n", file=sys.stderr)

    baseline_train = log_likelihood(train, BASE_TEMPERATURE_CP, RATING_SLOPE, SCRAMBLE_GAIN)
    baseline_test = log_likelihood(test, BASE_TEMPERATURE_CP, RATING_SLOPE, SCRAMBLE_GAIN)

    best = None
    for base_cp in BASE_GRID:
        for slope in SLOPE_GRID:
            for gain in GAIN_GRID:
                score = log_likelihood(train, base_cp, slope, gain)
                if best is None or score > best["train_ll"]:
                    best = {
                        "base_cp": base_cp,
                        "rating_slope": slope,
                        "scramble_gain": gain,
                        "train_ll": score,
                    }
    assert best is not None
    fitted_test = log_likelihood(test, best["base_cp"], best["rating_slope"], best["scramble_gain"])

    print("TEMPERATURE FIT — mean log-likelihood of the played move")
    print(f"  hand-set   base={BASE_TEMPERATURE_CP:.0f} slope={RATING_SLOPE} gain={SCRAMBLE_GAIN}")
    print(f"    train {baseline_train:.4f}   held-out {baseline_test:.4f}")
    print(
        f"  fitted     base={best['base_cp']:.0f} "
        f"slope={best['rating_slope']} gain={best['scramble_gain']}"
    )
    print(f"    train {best['train_ll']:.4f}   held-out {fitted_test:.4f}")
    improvement = fitted_test - baseline_test
    print(f"  held-out improvement: {improvement:+.4f} nats/move")

    # A parameter chosen at a grid edge means the search was truncated, not that the
    # likelihood peaked there. Report it rather than quietly presenting an edge as
    # an optimum.
    on_edge = [
        name
        for name, grid in (
            ("base_cp", BASE_GRID),
            ("rating_slope", SLOPE_GRID),
            ("scramble_gain", GAIN_GRID),
        )
        if best[name] in (min(grid), max(grid))
    ]
    if on_edge:
        print(f"  WARNING: at grid boundary: {', '.join(on_edge)} — widen the grid")

    print("\n  regimes under the fitted parameters:")
    regimes = [
        ("1500 comfortable (300s of 300+0)", 1500, 300.0, 300.0, 0.0),
        ("1500 blitz scramble (20s of 300+0)", 1500, 20.0, 300.0, 0.0),
        ("1500 bullet scramble (5s of 60+0)", 1500, 5.0, 60.0, 0.0),
    ]
    regime_temps = {}
    for name, rating, clock, base_seconds, increment in regimes:
        temp = temperature(
            rating,
            clock,
            base_seconds,
            increment,
            base_cp=best["base_cp"],
            rating_slope=best["rating_slope"],
            scramble_gain=best["scramble_gain"],
        )
        regime_temps[name] = temp
        resource = pressure(clock, base_seconds, increment)
        print(f"    {name:<38} T={temp:8.1f}  (pressure {resource:.3f})")

    values = list(regime_temps.values())
    distinguishable = all(
        abs(a - b) / min(a, b) > 0.10
        for i, a in enumerate(values)
        for b in values[i + 1 :]
    )
    print(f"  three regimes distinguishable (>10% apart): {distinguishable}")
    print(f"  held-out likelihood beats hand-set: {improvement > 0}")

    summary = {
        "n": len(rows),
        "n_train": len(train),
        "n_test": len(test),
        "depth": args.depth,
        "top_k": args.top_k,
        "coverage_in_top_k": coverage,
        "baseline": {
            "base_cp": BASE_TEMPERATURE_CP,
            "rating_slope": RATING_SLOPE,
            "scramble_gain": SCRAMBLE_GAIN,
            "train_ll": baseline_train,
            "test_ll": baseline_test,
        },
        "fitted": {**best, "test_ll": fitted_test},
        "held_out_improvement": improvement,
        "regime_temperatures": regime_temps,
        "regimes_distinguishable": distinguishable,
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
