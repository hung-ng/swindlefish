"""Probe one pre-specified rating x scramble level feature without changing production.

The candidate fills the level-side structural gap left by ADR 018 while preserving
side-swap symmetry:

    stm_rating_scaled * exp(-stm_clock / 15)
      - opp_rating_scaled * exp(-opp_clock / 15)

It is fitted on the existing game-level training split and judged on held-out games.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import polars as pl
from scipy.optimize import minimize

from scripts.regional_calibration import regional_report
from swindlefish.winprob.fit import (
    FitResult,
    build_features,
    log_loss,
    monotone_constraint_rows,
    predict,
    reliability,
    split_by_game,
)

DATA = Path("data/positions.parquet")
FIT = Path("data/winprob_fit.json")
TAU = 15.0


def sigmoid(z: np.ndarray) -> np.ndarray:
    out = np.empty_like(z)
    positive = z >= 0
    out[positive] = 1.0 / (1.0 + np.exp(-z[positive]))
    ez = np.exp(z[~positive])
    out[~positive] = ez / (1.0 + ez)
    return out


def interaction(frame: pl.DataFrame) -> np.ndarray:
    stm_r = (frame["stm_rating"].to_numpy().astype(np.float64) - 1600.0) / 1000.0
    opp_r = (frame["opp_rating"].to_numpy().astype(np.float64) - 1600.0) / 1000.0
    stm_s = np.exp(-np.maximum(frame["stm_clock"].to_numpy(), 0.0) / TAU)
    opp_s = np.exp(-np.maximum(frame["opp_clock"].to_numpy(), 0.0) / TAU)
    return stm_r * stm_s - opp_r * opp_s


def fit_candidate(x: np.ndarray, y: np.ndarray, start: np.ndarray) -> tuple[np.ndarray, object]:
    design = np.column_stack([x, np.ones(len(x))])
    constraint = np.column_stack(
        [monotone_constraint_rows(), np.zeros((len(monotone_constraint_rows()), 2))]
    )

    def objective(w: np.ndarray) -> tuple[float, np.ndarray]:
        p = sigmoid(design @ w)
        clipped = np.clip(p, 1e-12, 1.0 - 1e-12)
        loss = -np.mean(y * np.log(clipped) + (1.0 - y) * np.log(1.0 - clipped))
        gradient = design.T @ (p - y) / len(y)
        slack = constraint @ w
        violated = slack < 0.01
        if violated.any():
            shortfall = 0.01 - slack[violated]
            loss += 100.0 * np.sum(shortfall**2) / len(constraint)
            gradient -= 200.0 * (constraint[violated].T @ shortfall) / len(constraint)
        return loss, gradient

    result = minimize(
        objective,
        start,
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 1500, "ftol": 1e-14, "gtol": 1e-10},
    )
    return result.x, result


def summarize_slice(
    name: str,
    frame: pl.DataFrame,
    y: np.ndarray,
    *preds: tuple[str, np.ndarray],
) -> None:
    mask = ((frame["stm_rating"] <= 1000) & (frame["stm_clock"] < 10)).to_numpy()
    print(f"\n{name}: n={int(mask.sum()):,}, actual={y[mask].mean():.4f}")
    for label, pred in preds:
        print(
            f"  {label:<12} pred={pred[mask].mean():.4f} "
            f"resid={(pred[mask].mean() - y[mask].mean()) * 100:+.2f}pp "
            f"loss={log_loss(y[mask], pred[mask]):.5f}"
        )
    evals = frame["eval_cp"].to_numpy()
    print("  by eval band:")
    for lo, hi in [(-10001, -200), (-200, 200), (200, 10001)]:
        here = mask & (evals >= lo) & (evals < hi)
        if not here.any():
            continue
        values = [f"actual={y[here].mean():.3f}"]
        values.extend(f"{label}={pred[here].mean():.3f}" for label, pred in preds)
        print(f"    [{lo:>6},{hi:>6}): n={here.sum():>4}  " + "  ".join(values))


def main() -> None:
    frame = pl.read_parquet(DATA)
    artifact = FitResult.from_json(FIT)
    y = frame["result"].to_numpy().astype(np.float64)
    train, test = split_by_game(frame["game_id"].to_numpy(), seed=0)
    base = build_features(
        frame["eval_cp"].to_numpy(),
        frame["stm_rating"].to_numpy(),
        frame["opp_rating"].to_numpy(),
        frame["stm_clock"].to_numpy(),
        frame["opp_clock"].to_numpy(),
        frame["is_mate"].cast(pl.Boolean).to_numpy(),
    )
    x = np.column_stack([base, interaction(frame)])
    production_w = np.asarray(artifact.coefficients, dtype=np.float64)
    production = predict(base, production_w, artifact.intercept)
    start = np.concatenate([production_w, [0.0, artifact.intercept]])
    fitted, result = fit_candidate(x[train], y[train], start)
    candidate = sigmoid(x @ fitted[:-1] + fitted[-1])

    print(f"optimizer: success={result.success}, nit={result.nit}, message={result.message}")
    print(f"interaction coefficient: {fitted[-2]:+.6f}")
    print("\nheld-out log-loss")
    print(f"  production  {log_loss(y[test], production[test]):.8f}")
    print(f"  candidate   {log_loss(y[test], candidate[test]):.8f}")
    loss_delta = log_loss(y[test], candidate[test]) - log_loss(y[test], production[test])
    print(f"  delta       {loss_delta:+.8f}")

    summarize_slice(
        "held-out low-rating scramble",
        frame.filter(pl.Series(test)),
        y[test],
        ("production", production[test]),
        ("candidate", candidate[test]),
    )

    print("\nheld-out fixed regions (candidate minus actual)")
    test_frame = frame.filter(pl.Series(test))
    prod_stats = {s.name: s for s in regional_report(test_frame, production[test])}
    cand_stats = {s.name: s for s in regional_report(test_frame, candidate[test])}
    for name in sorted(cand_stats):
        p, c = prod_stats[name], cand_stats[name]
        print(
            f"  {name:<20} n={c.n:>7,}  production={p.residual_pp:+7.2f}pp "
            f"candidate={c.residual_pp:+7.2f}pp  change={c.residual_pp - p.residual_pp:+6.2f}pp"
        )

    print("\nheld-out reliability deciles (candidate gap)")
    for predicted, observed, count in reliability(y[test], candidate[test]):
        gap = (predicted - observed) * 100
        print(f"  n={count:>7,} pred={predicted:.4f} actual={observed:.4f} gap={gap:+.2f}pp")

    # Approximate standard error from the unpenalized observed information. This
    # answers identifiability; held-out performance answers usefulness.
    design = np.column_stack([x[train], np.ones(train.sum())])
    p = sigmoid(design @ fitted)
    info = (design * (p * (1.0 - p))[:, None]).T @ design
    covariance = np.linalg.pinv(info)
    se = float(np.sqrt(covariance[-2, -2]))
    print(f"\ninteraction SE={se:.6f}, z={fitted[-2] / se:+.2f}")

    report = {
        "feature": "stm_r*exp(-stm_clock/15)-opp_r*exp(-opp_clock/15)",
        "coefficient": float(fitted[-2]),
        "standard_error": se,
        "z": float(fitted[-2] / se),
        "production_test_log_loss": log_loss(y[test], production[test]),
        "candidate_test_log_loss": log_loss(y[test], candidate[test]),
        "optimizer_success": bool(result.success),
    }
    Path("data/scramble_interaction_probe.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
