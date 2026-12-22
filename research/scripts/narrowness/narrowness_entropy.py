"""Measure whether Maia policy entropy can substitute for narrowness (`k`).

Both features are intended to measure how difficult a position is for a human to
hold. Entropy is cheap to evaluate, while `k` requires a depth-12 / MultiPV-20
Stockfish search per row. If entropy carries most of `k`'s signal, the expensive
feature can be skipped.

The script measures the overlap between `log(k)` and Maia entropy on the existing
searched positions in `data/gate_narrowness.jsonl`. It also re-measures the `k`
gradient after the v2 curve's short-clock correction, testing whether the earlier
signal was time trouble the old curve could not express.

Ratings and clocks are not in the checkpoint; they come from `gate_moves.parquet`,
joined on FEN. Maia is rating-conditioned, so each position is evaluated under the
network nearest the mover's own rating.

Absolute throw *levels* here are not publishable — `gate_moves.parquet` oversamples
scrambles by construction. Only gradients and relative comparisons are findings.

Usage:
    uv run python research/scripts/narrowness/narrowness_entropy.py
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

import chess
import numpy as np
import polars as pl

from swindlefish.engines.maia import MaiaPool, nearest_maia_rating

# `k` is capped at the multipv width, so log(k) spans log(1)..log(20).
K_BUCKETS = ((1, 1), (2, 3), (4, 11), (12, 20))


def load_positions(checkpoint: Path, moves_path: Path) -> pl.DataFrame:
    """Join the searched narrowness rows to their ratings and clocks."""
    rows = [json.loads(line) for line in checkpoint.read_text().splitlines() if line.strip()]
    narrow = pl.DataFrame(rows)

    moves = pl.read_parquet(moves_path).unique(subset=["fen"])
    joined = narrow.join(moves, on="fen", how="left")

    missing = joined["stm_rating"].null_count()
    if missing:
        raise SystemExit(f"{missing} of {joined.height} positions have no move row; cannot proceed")
    return joined


def policy_entropy(policy: dict[chess.Move, float]) -> tuple[float, float, int]:
    """Shannon entropy in nats, the top move's mass, and the legal-move count.

    Entropy is the diffuseness of the network's opinion: near 0 when one move carries
    all the mass (a position a human finds obvious), rising as club players would
    disagree with themselves. Top-1 mass is reported alongside because it is the same
    intuition without entropy's sensitivity to a long tail of near-zero moves.
    """
    masses = [p for p in policy.values() if p > 0]
    if not masses:
        return float("nan"), float("nan"), 0
    entropy = -sum(p * math.log(p) for p in masses)
    return entropy, max(masses), len(policy)


def evaluate(frame: pl.DataFrame, pool: MaiaPool, progress_every: int = 100) -> pl.DataFrame:
    """Attach Maia entropy and top-1 mass to every position."""
    entropies: list[float] = []
    top1_masses: list[float] = []
    legal_counts: list[int] = []

    started = time.monotonic()
    total = frame.height

    for index, row in enumerate(frame.iter_rows(named=True), start=1):
        board = chess.Board(row["fen"])
        rating = nearest_maia_rating(int(row["stm_rating"]))
        entropy, top1, legal = policy_entropy(pool.policy(board, rating))

        entropies.append(entropy)
        top1_masses.append(top1)
        legal_counts.append(legal)

        if index % progress_every == 0:
            elapsed = time.monotonic() - started
            rate = index / elapsed if elapsed else 0.0
            remaining = (total - index) / rate if rate else 0.0
            print(
                f"  {index:,}/{total:,} positions  ({rate:.1f}/s, ~{remaining / 60:.1f} min left)",
                file=sys.stderr,
                flush=True,
            )

    return frame.with_columns(
        maia_entropy=pl.Series(entropies, dtype=pl.Float64),
        maia_top1=pl.Series(top1_masses, dtype=pl.Float64),
        maia_legal=pl.Series(legal_counts, dtype=pl.Int32),
    )


def logistic_log_loss(features: np.ndarray, target: np.ndarray) -> float:
    """Held-in log-loss of a logistic fit, by Newton-IRLS with an intercept.

    Held-in rather than cross-validated, matching how ADR 018 scored the material and
    queen-presence candidates on this same file. With 1,487 rows and at most a handful
    of coefficients the optimism is small, and it is shared by every model compared
    here.
    """
    n = features.shape[0]
    design = np.column_stack([np.ones(n), features]) if features.size else np.ones((n, 1))
    weights = np.zeros(design.shape[1])

    for _ in range(100):
        z = design @ weights
        p = 1.0 / (1.0 + np.exp(-z))
        gradient = design.T @ (target - p)
        w = np.clip(p * (1 - p), 1e-10, None)
        hessian = design.T @ (design * w[:, None])
        try:
            step = np.linalg.solve(hessian + 1e-9 * np.eye(design.shape[1]), gradient)
        except np.linalg.LinAlgError:
            break
        weights += step
        if np.max(np.abs(step)) < 1e-10:
            break

    p = np.clip(1.0 / (1.0 + np.exp(-(design @ weights))), 1e-12, 1 - 1e-12)
    return float(-np.mean(target * np.log(p) + (1 - target) * np.log(1 - p)))


def bucket_table(frame: pl.DataFrame, column: str, buckets: tuple) -> list[dict]:
    """Throw rate and mean entropy per `k` bucket."""
    out = []
    for low, high in buckets:
        subset = frame.filter((pl.col(column) >= low) & (pl.col(column) <= high))
        if subset.is_empty():
            continue
        out.append(
            {
                "bucket": f"{low}" if low == high else f"{low}-{high}",
                "n": subset.height,
                "throw_rate": float(subset["threw"].mean()),
                "mean_entropy": float(subset["maia_entropy"].mean()),
                "mean_top1": float(subset["maia_top1"].mean()),
            }
        )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", default="data/gate_narrowness.jsonl")
    parser.add_argument("--moves", default="data/gate_moves.parquet")
    parser.add_argument("--out", default="data/narrowness_entropy.json")
    parser.add_argument("--cache", default="data/narrowness_entropy.parquet")
    parser.add_argument("--backend", default="eigen")
    args = parser.parse_args()

    frame = load_positions(Path(args.checkpoint), Path(args.moves))
    print(f"loaded {frame.height:,} searched positions", flush=True)

    cache = Path(args.cache)
    if cache.exists():
        print(f"reusing Maia policies from {cache}", flush=True)
        frame = pl.read_parquet(cache)
    else:
        with MaiaPool(backend=args.backend) as pool:
            frame = evaluate(frame, pool)
        # Stored with the policies so a later run that reuses them can still say
        # which lc0 build produced them (ADR 024).
        frame = frame.with_columns(pl.lit(pool.identity).alias("lc0"))
        frame.write_parquet(cache)
        print(f"wrote {cache}", flush=True)

    frame = frame.filter(pl.col("maia_entropy").is_not_nan())
    threw = frame["threw"].to_numpy().astype(float)
    log_k = np.log(frame["k"].to_numpy().astype(float))
    entropy = frame["maia_entropy"].to_numpy()
    top1 = frame["maia_top1"].to_numpy()

    # The overlap question: are these two measuring the same thing?
    correlations = {
        "pearson_logk_entropy": float(np.corrcoef(log_k, entropy)[0, 1]),
        "spearman_logk_entropy": float(
            np.corrcoef(
                pl.Series(log_k).rank().to_numpy(),
                pl.Series(entropy).rank().to_numpy(),
            )[0, 1]
        ),
        "pearson_logk_top1": float(np.corrcoef(log_k, top1)[0, 1]),
    }

    # Predicting `threw`, on the same scale ADR 018 records for this file
    # (intercept 0.2357, log(k) 0.1942).
    models = {
        "intercept_only": logistic_log_loss(np.empty((frame.height, 0)), threw),
        "log_k": logistic_log_loss(log_k[:, None], threw),
        "maia_entropy": logistic_log_loss(entropy[:, None], threw),
        "maia_top1": logistic_log_loss(top1[:, None], threw),
        "log_k + maia_entropy": logistic_log_loss(np.column_stack([log_k, entropy]), threw),
    }

    lc0 = (
        sorted(frame["lc0"].drop_nulls().unique().to_list())
        if "lc0" in frame.columns
        else ["not recorded: policies cached before ADR 024"]
    )
    report = {
        "engines": {"lc0": "; ".join(lc0)},
        "n": frame.height,
        "correlations": correlations,
        "log_loss": models,
        "k_buckets": bucket_table(frame, "k", K_BUCKETS),
        "note": (
            "Absolute throw levels are not publishable: gate_moves.parquet oversamples "
            "scrambles by construction. Gradients and relative comparisons only."
        ),
    }

    Path(args.out).write_text(json.dumps(report, indent=2) + "\n")

    print()
    print(f"n = {frame.height:,}")
    print()
    print("Overlap between log(k) and Maia entropy")
    for name, value in correlations.items():
        print(f"  {name:<28} {value:+.4f}")
    print()
    print("Predicting `threw`, log-loss (lower is better)")
    for name, value in sorted(models.items(), key=lambda kv: kv[1]):
        print(f"  {name:<28} {value:.4f}")
    print()
    print("By k bucket")
    print(f"  {'k':<8} {'n':>6} {'threw':>8} {'entropy':>9} {'top1':>7}")
    for row in report["k_buckets"]:
        print(
            f"  {row['bucket']:<8} {row['n']:>6,} {row['throw_rate']:>7.1%} "
            f"{row['mean_entropy']:>9.3f} {row['mean_top1']:>7.3f}"
        )
    print()
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
