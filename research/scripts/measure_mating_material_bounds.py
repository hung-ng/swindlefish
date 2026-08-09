"""Measure the outcome impact of the browser's rules-derived material bound.

The production fitting parquet does not retain FENs, so this is deliberately not
presented as a repeat of its held-out 0.575 log-loss measurement. It uses the
deterministic 100,004-position FEN pilot recovered for the narrowness experiment
and python-chess's independent per-colour insufficient-material predicate.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import chess
import numpy as np
import polars as pl

from swindlefish.narrowness import file_sha256
from swindlefish.winprob.fit import FitResult, build_features, log_loss, predict

MAX_ABS_LOG_LOSS_DELTA = 0.0001


def score_bounds(fen: str) -> tuple[float, float]:
    """Rules-derived interval for the FEN's active colour."""
    board = chess.Board(fen)
    side = board.turn
    opponent = not side
    lo = 0.0 if not board.has_insufficient_material(opponent) else 0.5
    hi = 1.0 if not board.has_insufficient_material(side) else 0.5
    return lo, hi


def apply_mating_material_bounds(fens: list[str], predictions: np.ndarray) -> np.ndarray:
    """Clamp predictions row by row using the independent Python predicate."""
    values = np.asarray(predictions, dtype=np.float64)
    if len(fens) != len(values):
        raise ValueError(f"FEN/prediction length mismatch: {len(fens)} != {len(values)}")

    bounded = values.copy()
    for index, fen in enumerate(fens):
        lo, hi = score_bounds(fen)
        bounded[index] = np.clip(bounded[index], lo, hi)
    return bounded


def build_report(
    target: np.ndarray, unbounded: np.ndarray, bounded: np.ndarray
) -> dict[str, object]:
    """Compute the pre-registered same-row impact gate."""
    target_values = np.asarray(target, dtype=np.float64)
    unbounded_values = np.asarray(unbounded, dtype=np.float64)
    bounded_values = np.asarray(bounded, dtype=np.float64)
    if not (len(target_values) == len(unbounded_values) == len(bounded_values)):
        raise ValueError("target and prediction lengths must match")

    unbounded_loss = log_loss(target_values, unbounded_values)
    bounded_loss = log_loss(target_values, bounded_values)
    delta = bounded_loss - unbounded_loss
    return {
        "n": len(target_values),
        "bound_firing_count": int(np.count_nonzero(unbounded_values != bounded_values)),
        "unbounded_log_loss": unbounded_loss,
        "bounded_log_loss": bounded_loss,
        "bounded_minus_unbounded": delta,
        "max_abs_log_loss_delta": MAX_ABS_LOG_LOSS_DELTA,
        "passed": bool(abs(delta) < MAX_ABS_LOG_LOSS_DELTA),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sample",
        type=Path,
        default=Path("data/narrowness_sample.parquet"),
        help="Deterministic whole-game sample containing FENs",
    )
    parser.add_argument(
        "--fit",
        type=Path,
        default=Path("data/winprob_fit.json"),
        help="Production fitted coefficients",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("data/mating_material_bounds.json"),
        help="Ignored JSON report path",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    frame = pl.read_parquet(args.sample).filter(pl.col("is_pilot"))
    artifact = FitResult.from_json(args.fit)
    features = build_features(
        frame["eval_cp"].to_numpy(),
        frame["stm_rating"].to_numpy(),
        frame["opp_rating"].to_numpy(),
        frame["stm_clock"].to_numpy(),
        frame["opp_clock"].to_numpy(),
        frame["is_mate"].cast(pl.Boolean).to_numpy(),
    )
    unbounded = predict(
        features,
        np.asarray(artifact.coefficients, dtype=np.float64),
        artifact.intercept,
    )
    bounded = apply_mating_material_bounds(frame["fen"].to_list(), unbounded)
    report = {
        "scope": "deterministic_fen_pilot_not_held_out",
        "sample_sha256": file_sha256(args.sample),
        **build_report(frame["result"].to_numpy(), unbounded, bounded),
    }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n")

    verdict = "PASS" if report["passed"] else "FAIL"
    print(f"MATING-MATERIAL OUTCOME-IMPACT GATE: {verdict}")
    print(f"  rows:                       {report['n']:,}")
    print(f"  bound fired:                {report['bound_firing_count']:,}")
    print(f"  unbounded log-loss:         {report['unbounded_log_loss']:.8f}")
    print(f"  bounded log-loss:           {report['bounded_log_loss']:.8f}")
    print(f"  bounded minus unbounded:    {report['bounded_minus_unbounded']:+.8f}")
    print(f"  |delta| < {MAX_ABS_LOG_LOSS_DELTA:.4f}:          {verdict}")
    print(f"  report: {args.out}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
