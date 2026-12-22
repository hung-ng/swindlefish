"""Fit matched control/`k` curves and apply the pre-registered pilot or full gate."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import polars as pl

from scripts.regional_calibration import regional_report
from swindlefish.narrowness import (
    SEARCH_DEPTH,
    SEARCH_MULTIPV,
    SearchIdentity,
    file_sha256,
    load_checkpoint,
    validate_pilot_report,
    validate_resume,
)
from swindlefish.winprob.fit import (
    FEATURE_NAMES,
    FitResult,
    build_features,
    fit_monotone,
    log_loss,
    max_calibration_error,
    monotone_constraint_rows,
    predict,
    reliability,
    split_by_game,
)

PILOT_IMPROVEMENT = 0.0030
FULL_MAX_LOG_LOSS = 0.5700
MAX_CALIBRATION_PP = 3.0
MAX_REGION_REGRESSION_PP = 1.0
SHAPE_RATINGS = (800, 1200, 1600, 2000, 2400, 2800)
SHAPE_CLOCKS = (1.0, 5.0, 15.0, 60.0, 300.0, 1800.0)
SHAPE_K = (0, 1, 3, 12, 20)


@dataclass(frozen=True, slots=True)
class Comparison:
    frame: pl.DataFrame
    target: np.ndarray
    game_id: np.ndarray
    k: np.ndarray
    control_features: np.ndarray
    candidate_features: np.ndarray
    train_mask: np.ndarray
    test_mask: np.ndarray


def build_comparison(frame: pl.DataFrame, searches: dict[int, dict], seed: int = 0) -> Comparison:
    """Join complete search results and construct one shared game-level split."""
    sample_ids = [int(value) for value in frame["sample_row_id"].to_list()]
    missing = [sample_id for sample_id in sample_ids if sample_id not in searches]
    if missing:
        raise ValueError(f"missing {len(missing)} search rows; first={missing[0]}")
    errors = [sample_id for sample_id in sample_ids if searches[sample_id].get("error")]
    if errors:
        raise ValueError(f"search error rows remain; first={errors[0]}")

    k = np.asarray([int(searches[sample_id]["k"]) for sample_id in sample_ids])
    control = build_features(
        frame["eval_cp"].to_numpy(),
        frame["stm_rating"].to_numpy(),
        frame["opp_rating"].to_numpy(),
        frame["stm_clock"].to_numpy(),
        frame["opp_clock"].to_numpy(),
        frame["is_mate"].cast(pl.Boolean).to_numpy(),
    )
    candidate = np.column_stack([control, np.log1p(k)])
    game_id = frame["game_id"].to_numpy()
    train, test = split_by_game(game_id, seed=seed)
    return Comparison(
        frame=frame,
        target=frame["result"].to_numpy().astype(np.float64),
        game_id=game_id,
        k=k,
        control_features=control,
        candidate_features=candidate,
        train_mask=train,
        test_mask=test,
    )


def evaluate_gate(
    *,
    scope: str,
    control_loss: float,
    candidate_loss: float,
    max_calibration_pp: float,
    max_region_regression_pp: float,
    shape_passed: bool,
) -> dict[str, object]:
    """Pure threshold function; exact boundaries are unit tested."""
    if scope not in {"pilot", "full"}:
        raise ValueError(f"unknown scope {scope!r}")
    accuracy_passed = (
        control_loss - candidate_loss >= PILOT_IMPROVEMENT
        if scope == "pilot"
        else candidate_loss <= FULL_MAX_LOG_LOSS
    )
    calibration_passed = max_calibration_pp <= MAX_CALIBRATION_PP
    regions_passed = max_region_regression_pp <= MAX_REGION_REGRESSION_PP
    passed = accuracy_passed and calibration_passed and regions_passed and shape_passed
    return {
        "passed": bool(passed),
        "accuracy_passed": bool(accuracy_passed),
        "calibration_passed": bool(calibration_passed),
        "regions_passed": bool(regions_passed),
        "shape_passed": bool(shape_passed),
    }


def game_bootstrap_interval(
    game_id: np.ndarray,
    loss_delta: np.ndarray,
    *,
    replicates: int = 2_000,
    seed: int = 0,
) -> tuple[float, float]:
    """Cluster bootstrap candidate-minus-control loss while retaining row weights."""
    unique, inverse = np.unique(game_id, return_inverse=True)
    sums = np.bincount(inverse, weights=loss_delta)
    counts = np.bincount(inverse)
    rng = np.random.default_rng(seed)
    estimates = np.empty(replicates, dtype=np.float64)
    for index in range(replicates):
        sampled = rng.integers(0, len(unique), len(unique))
        estimates[index] = sums[sampled].sum() / counts[sampled].sum()
    low, high = np.quantile(estimates, [0.025, 0.975])
    return float(low), float(high)


def _row_loss(target: np.ndarray, predictions: np.ndarray) -> np.ndarray:
    clipped = np.clip(predictions, 1e-12, 1.0 - 1e-12)
    return -(target * np.log(clipped) + (1.0 - target) * np.log(1.0 - clipped))


def _shape_check(coefficients: np.ndarray, intercept: float) -> tuple[bool, list[str]]:
    problems: list[str] = []
    cps = np.arange(-1000, 1001, 25)
    for rating in SHAPE_RATINGS:
        for clock in SHAPE_CLOCKS:
            base = build_features(
                cps,
                np.full(len(cps), rating),
                np.full(len(cps), rating),
                np.full(len(cps), clock, dtype=float),
                np.full(len(cps), clock, dtype=float),
                np.zeros(len(cps), dtype=bool),
            )
            for k in SHAPE_K:
                features = np.column_stack([base, np.full(len(cps), np.log1p(k))])
                curve = predict(features, coefficients, intercept)
                label = f"rating={rating}, clock={clock}, k={k}"
                if np.any(np.diff(curve) < -1e-9):
                    problems.append(f"non-monotonic at {label}")
                if not np.all((curve >= 0.0) & (curve <= 1.0)):
                    problems.append(f"out of bounds at {label}")
                if curve[0] > 0.5:
                    problems.append(f"-1000cp exceeds 0.5 at {label}")
                if curve[-1] < 0.5:
                    problems.append(f"+1000cp below 0.5 at {label}")
    return not problems, problems


def _region_metrics(
    frame: pl.DataFrame, control: np.ndarray, candidate: np.ndarray
) -> tuple[list[dict[str, object]], float]:
    control_stats = {stat.name: stat for stat in regional_report(frame, control)}
    candidate_stats = {stat.name: stat for stat in regional_report(frame, candidate)}
    rows: list[dict[str, object]] = []
    maximum = 0.0
    for name in sorted(candidate_stats):
        before = control_stats[name]
        after = candidate_stats[name]
        regression = abs(after.residual_pp) - abs(before.residual_pp)
        maximum = max(maximum, regression)
        rows.append(
            {
                "name": name,
                "n": after.n,
                "control_residual_pp": before.residual_pp,
                "candidate_residual_pp": after.residual_pp,
                "absolute_regression_pp": regression,
            }
        )
    return rows, maximum


def _k_buckets(k: np.ndarray, target: np.ndarray, predictions: np.ndarray) -> list[dict]:
    rows = []
    for name, selected in (
        ("0", k == 0),
        ("1", k == 1),
        ("2-3", (k >= 2) & (k <= 3)),
        ("4-11", (k >= 4) & (k <= 11)),
        ("12-20", k >= 12),
    ):
        if not selected.any():
            continue
        rows.append(
            {
                "bucket": name,
                "n": int(selected.sum()),
                "actual": float(target[selected].mean()),
                "predicted": float(predictions[selected].mean()),
                "log_loss": log_loss(target[selected], predictions[selected]),
            }
        )
    return rows


def _coefficient_se(features: np.ndarray, weights: np.ndarray) -> float:
    design = np.column_stack([features, np.ones(len(features))])
    probabilities = 1.0 / (1.0 + np.exp(-(design @ weights)))
    information = (design * (probabilities * (1.0 - probabilities))[:, None]).T @ design
    covariance = np.linalg.pinv(information)
    return float(np.sqrt(covariance[-2, -2]))


def validate_inputs(
    sample: Path,
    search_manifest: Path,
    scope: str,
    pilot_report: Path,
) -> SearchIdentity:
    """Bind a fit to the evidence settings and authorize full scope."""
    identity = SearchIdentity(
        input_sha256=file_sha256(sample),
        depth=SEARCH_DEPTH,
        multipv=SEARCH_MULTIPV,
    )
    validate_resume(search_manifest, identity)
    if scope == "full":
        validate_pilot_report(pilot_report, identity)
    elif scope != "pilot":
        raise ValueError(f"unknown scope {scope!r}")
    return identity


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=Path("data/narrowness_sample.parquet"))
    parser.add_argument("--searches", type=Path, default=Path("data/narrowness_search.jsonl"))
    parser.add_argument(
        "--search-manifest",
        type=Path,
        default=Path("data/narrowness_search_manifest.json"),
    )
    parser.add_argument("--production-fit", type=Path, default=Path("data/winprob_fit.json"))
    parser.add_argument(
        "--pilot-report",
        type=Path,
        default=Path("data/narrowness_pilot_report.json"),
    )
    parser.add_argument("--scope", choices=("pilot", "full"), default="pilot")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--bootstrap-replicates", type=int, default=2_000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    out = args.out or Path(f"data/narrowness_{args.scope}_report.json")

    try:
        identity = validate_inputs(
            args.sample,
            args.search_manifest,
            args.scope,
            args.pilot_report,
        )
    except ValueError as exc:
        raise SystemExit(f"fit refused: {exc}") from exc

    frame = pl.read_parquet(args.sample)
    if args.scope == "pilot":
        frame = frame.filter(pl.col("is_pilot"))
    comparison = build_comparison(frame, load_checkpoint(args.searches), seed=args.seed)
    train = comparison.train_mask
    test = comparison.test_mask

    control_coefficients, control_intercept = fit_monotone(
        comparison.control_features[train], comparison.target[train]
    )
    base_constraints = monotone_constraint_rows()
    candidate_constraints = np.column_stack([base_constraints, np.zeros(len(base_constraints))])
    candidate_coefficients, candidate_intercept = fit_monotone(
        comparison.candidate_features[train],
        comparison.target[train],
        constraint_rows=candidate_constraints,
    )
    control_predictions = predict(
        comparison.control_features, control_coefficients, control_intercept
    )
    candidate_predictions = predict(
        comparison.candidate_features, candidate_coefficients, candidate_intercept
    )

    control_loss = log_loss(comparison.target[test], control_predictions[test])
    candidate_loss = log_loss(comparison.target[test], candidate_predictions[test])
    loss_delta = _row_loss(comparison.target[test], candidate_predictions[test]) - _row_loss(
        comparison.target[test], control_predictions[test]
    )
    interval = game_bootstrap_interval(
        comparison.game_id[test],
        loss_delta,
        replicates=args.bootstrap_replicates,
        seed=args.seed,
    )

    test_frame = comparison.frame.filter(pl.Series(test))
    curve = reliability(comparison.target[test], candidate_predictions[test])
    calibration_error = max_calibration_error(curve)
    regions, max_region_regression = _region_metrics(
        test_frame, control_predictions[test], candidate_predictions[test]
    )
    shape_passed, shape_problems = _shape_check(candidate_coefficients, candidate_intercept)
    gate = evaluate_gate(
        scope=args.scope,
        control_loss=control_loss,
        candidate_loss=candidate_loss,
        max_calibration_pp=calibration_error,
        max_region_regression_pp=max_region_regression,
        shape_passed=shape_passed,
    )

    production_artifact = FitResult.from_json(args.production_fit)
    production_predictions = predict(
        comparison.control_features,
        np.asarray(production_artifact.coefficients),
        production_artifact.intercept,
    )
    combined_weights = np.concatenate([candidate_coefficients, [candidate_intercept]])
    coefficient_se = _coefficient_se(comparison.candidate_features[train], combined_weights)
    report = {
        "scope": args.scope,
        "pilot_passed": bool(gate["passed"]) if args.scope == "pilot" else None,
        "passed": bool(gate["passed"]),
        "gate": gate,
        "sample_sha256": identity.input_sha256,
        "search_identity": asdict(identity),
        "n": comparison.frame.height,
        "n_train": int(train.sum()),
        "n_test": int(test.sum()),
        "n_train_games": int(np.unique(comparison.game_id[train]).size),
        "n_test_games": int(np.unique(comparison.game_id[test]).size),
        "production_context_test_log_loss": log_loss(
            comparison.target[test], production_predictions[test]
        ),
        "control_test_log_loss": control_loss,
        "candidate_test_log_loss": candidate_loss,
        "candidate_minus_control": candidate_loss - control_loss,
        "candidate_minus_control_bootstrap_95": list(interval),
        "max_calibration_error_pp": calibration_error,
        "reliability": [
            {"predicted": pred, "actual": actual, "n": count} for pred, actual, count in curve
        ],
        "max_region_regression_pp": max_region_regression,
        "regions": regions,
        "shape_passed": shape_passed,
        "shape_problems": shape_problems,
        "k_coefficient": float(candidate_coefficients[-1]),
        "k_coefficient_se": coefficient_se,
        "k_coefficient_z": float(candidate_coefficients[-1] / coefficient_se),
        "k_buckets": _k_buckets(
            comparison.k[test], comparison.target[test], candidate_predictions[test]
        ),
        "control_feature_names": list(FEATURE_NAMES),
        "candidate_feature_names": [*FEATURE_NAMES, "log1p(k)"],
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n")

    verdict = "PASS" if gate["passed"] else "FAIL"
    print(f"{args.scope.upper()} GATE: {verdict}")
    print(f"  matched control: {control_loss:.8f}")
    print(f"  with log1p(k):   {candidate_loss:.8f}")
    print(f"  improvement:     {control_loss - candidate_loss:+.8f}")
    print(f"  bootstrap delta: [{interval[0]:+.8f}, {interval[1]:+.8f}]")
    print(f"  calibration max: {calibration_error:.2f}pp")
    print(f"  region regression max: {max_region_regression:.2f}pp")
    print(f"  shape: {'PASS' if shape_passed else 'FAIL'}")
    print(f"  report: {out}")
    return 0 if gate["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
