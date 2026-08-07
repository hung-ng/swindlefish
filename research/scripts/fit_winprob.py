"""Plan 001 Phase 3 — fit the human win-probability curve and check acceptance.

Reads `positions.parquet`, fits the model, evaluates every acceptance criterion the
plan sets out, and writes the versioned artifact. One command, reproducible:

    uv run python research/scripts/fit_winprob.py

Acceptance criteria (plan 001 Phase 3):

- Calibration within +/-3pp across deciles, on **held-out games**
- Beats both baselines on held-out log-loss
- Monotonic in eval, sane at sparse extremes
- Artifact versioned in `data/`
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import polars as pl

from scripts.regional_calibration import regional_report
from swindlefish.winprob.baselines import LichessFormula, StockfishWDL
from swindlefish.winprob.fit import (
    FEATURE_NAMES,
    FitResult,
    build_features,
    fit_monotone,
    log_loss,
    max_calibration_error,
    predict,
    reliability,
    split_by_game,
)
from swindlefish.winprob.model import FittedWinProb

CALIBRATION_TOLERANCE_PP = 3.0

# Rating x clock grid used for the monotonicity and extrapolation checks. Includes
# deliberately sparse corners (a 2800 player with 2 seconds) because that is where
# a flexible model misbehaves and where the plan asks us to look.
CHECK_RATINGS = (800, 1200, 1600, 2000, 2400, 2800)
CHECK_CLOCKS = (1.0, 5.0, 15.0, 60.0, 300.0, 1800.0)


def load_dataset(path: Path) -> pl.DataFrame:
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/extract_dataset.py first.")
    return pl.read_parquet(path)


def baseline_predictions(frame: pl.DataFrame) -> dict[str, np.ndarray]:
    """Baseline predictions on the same rows, for a like-for-like comparison."""
    eval_cp = frame["eval_cp"].to_numpy()
    lichess = LichessFormula()
    stockfish = StockfishWDL()

    # Both baselines are pure functions of eval, so evaluate once per distinct
    # eval and gather. Turns millions of Python calls into a few thousand.
    unique, inverse = np.unique(eval_cp, return_inverse=True)
    return {
        lichess.name: np.array([lichess.predict(int(c)) for c in unique])[inverse],
        stockfish.name: np.array([stockfish.predict(int(c)) for c in unique])[inverse],
    }


def check_monotonic_and_sane(model: FittedWinProb) -> tuple[bool, list[str]]:
    """Monotonic in eval, bounded, and no absurdities in sparse corners."""
    problems: list[str] = []
    monotonic = True

    for rating in CHECK_RATINGS:
        for clock in CHECK_CLOCKS:
            curve = [
                model.predict(
                    cp, stm_rating=rating, opp_rating=rating, stm_clock=clock, opp_clock=clock
                )
                for cp in range(-1000, 1001, 25)
            ]

            if any(b < a - 1e-9 for a, b in zip(curve, curve[1:], strict=False)):
                monotonic = False
                problems.append(f"non-monotonic at rating={rating}, clock={clock}s")

            if not all(0.0 <= v <= 1.0 for v in curve):
                problems.append(f"out-of-range prediction at rating={rating}, clock={clock}s")

            # A lost position must not be predicted as better than an equal one,
            # and a won position must not be worse. Sanity, not calibration.
            if curve[0] > 0.5:
                problems.append(
                    f"-10 pawns predicts {curve[0]:.1%} (>50%) at rating={rating}, clock={clock}s"
                )
            if curve[-1] < 0.5:
                problems.append(
                    f"+10 pawns predicts {curve[-1]:.1%} (<50%) at rating={rating}, clock={clock}s"
                )

    return monotonic, problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/positions.parquet")
    parser.add_argument("--out", default="data/winprob_fit.json")
    parser.add_argument("--test-fraction", type=float, default=0.2)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--plot", default="data/winprob_fit.png")
    args = parser.parse_args()

    frame = load_dataset(Path(args.data))
    print(f"loaded {frame.height:,} positions from {frame['game_id'].n_unique():,} games")

    game_id = frame["game_id"].to_numpy()
    target = frame["result"].to_numpy().astype(np.float64)
    features = build_features(
        frame["eval_cp"].to_numpy(),
        frame["stm_rating"].to_numpy(),
        frame["opp_rating"].to_numpy(),
        frame["stm_clock"].to_numpy(),
        frame["opp_clock"].to_numpy(),
        frame["is_mate"].cast(pl.Boolean).to_numpy(),
    )

    train_mask, test_mask = split_by_game(game_id, args.test_fraction, args.seed)
    n_train_games = int(np.unique(game_id[train_mask]).size)
    n_test_games = int(np.unique(game_id[test_mask]).size)
    print(
        f"split by game: {train_mask.sum():,} train / {test_mask.sum():,} test "
        f"({n_train_games:,} / {n_test_games:,} games)"
    )

    # Constrained fit (ADR 018). The 14-feature design can fit the near-flat outcome
    # curve that low-rated scrambles genuinely have, and unconstrained it overshoots
    # that flattening into a sign inversion at sparse corners — 69.6% when down ten
    # pawns at rating 800 with 1s, on 0.24% support. The constraint forbids the
    # inversion without forcing the curve steep.
    coefficients, intercept = fit_monotone(features[train_mask], target[train_mask])

    train_pred = predict(features[train_mask], coefficients, intercept)
    test_pred = predict(features[test_mask], coefficients, intercept)
    train_loss = log_loss(target[train_mask], train_pred)
    test_loss = log_loss(target[test_mask], test_pred)

    print("\ncoefficients:")
    for name, value in zip(FEATURE_NAMES, coefficients, strict=True):
        print(f"  {name:<18} {value:>8.4f}")
    print(f"  {'intercept':<18} {intercept:>8.4f}")

    # --- Acceptance 1: beats both baselines on held-out log-loss ---------------
    test_frame = frame.filter(pl.Series(test_mask))
    baselines = baseline_predictions(test_frame)
    baseline_losses = {
        name: log_loss(target[test_mask], preds) for name, preds in baselines.items()
    }

    print("\n" + "=" * 66)
    print("ACCEPTANCE — held-out log-loss (lower is better)")
    print("=" * 66)
    print(f"  {'fitted':<20} {test_loss:.5f}")
    beats_all = True
    for name, loss in sorted(baseline_losses.items(), key=lambda kv: kv[1]):
        delta = loss - test_loss
        verdict = "beaten" if delta > 0 else "NOT BEATEN"
        print(f"  {name:<20} {loss:.5f}   ({delta:+.5f} vs fitted — {verdict})")
        if delta <= 0:
            beats_all = False

    # --- Acceptance 2: calibration within +/-3pp on held-out games -------------
    curve = reliability(target[test_mask], test_pred)
    calibration_error = max_calibration_error(curve)

    print("\n" + "=" * 66)
    print("ACCEPTANCE — calibration on held-out games (deciles)")
    print("=" * 66)
    print(f"  {'predicted':>10} {'observed':>10} {'gap (pp)':>10} {'n':>10}")
    for predicted, observed, count in curve:
        gap = (predicted - observed) * 100
        print(f"  {predicted:>9.1%} {observed:>10.1%} {gap:>+10.2f} {count:>10,}")
    calibrated = calibration_error <= CALIBRATION_TOLERANCE_PP

    # --- Acceptance 3: per-region calibration (ADR 018) ------------------------
    # Deciles of the predicted distribution cannot surface a subpopulation defined
    # by a feature the model lacks: mate rows land in a decile dominated by
    # well-calibrated non-mate rows and their error averages away. These slices are
    # what the v2 features were added to fix, so they are reported explicitly.
    print("\n" + "=" * 66)
    print("ACCEPTANCE — per-region calibration on held-out games")
    print("=" * 66)
    print(f"  {'region':<20} {'n':>9} {'pred':>7} {'actual':>7} {'resid':>9}")
    for stat in sorted(
        regional_report(test_frame, test_pred), key=lambda s: -abs(s.residual_pp)
    ):
        print(
            f"  {stat.name:<20} {stat.n:>9,} {stat.mean_predicted:>7.4f} "
            f"{stat.mean_actual:>7.4f} {stat.residual_pp:>+8.2f}pp"
        )
    print(
        f"\n  max |gap| = {calibration_error:.2f}pp "
        f"(tolerance {CALIBRATION_TOLERANCE_PP}pp) — "
        f"{'PASS' if calibrated else 'FAIL'}"
    )

    # --- Acceptance 3: monotonic and sane at the extremes ---------------------
    result = FitResult(
        coefficients=coefficients.tolist(),
        intercept=intercept,
        feature_names=list(FEATURE_NAMES),
        n_train=int(train_mask.sum()),
        n_test=int(test_mask.sum()),
        n_train_games=n_train_games,
        n_test_games=n_test_games,
        train_log_loss=train_loss,
        test_log_loss=test_loss,
    )
    model = FittedWinProb(coefficients, intercept)
    monotonic, problems = check_monotonic_and_sane(model)

    print("\n" + "=" * 66)
    print("ACCEPTANCE — monotonicity and extrapolation")
    print("=" * 66)
    print(
        f"  monotonic in eval across {len(CHECK_RATINGS)}x{len(CHECK_CLOCKS)} "
        f"rating/clock grid: {'PASS' if monotonic else 'FAIL'}"
    )
    if problems:
        for problem in problems[:10]:
            print(f"    - {problem}")
        if len(problems) > 10:
            print(f"    ... and {len(problems) - 10} more")
    else:
        print("  no absurdities at sparse extremes: PASS")

    # --- Artifact -------------------------------------------------------------
    out_path = Path(args.out)
    result.to_json(out_path)
    print(f"\n  artifact written to {out_path}")

    if write_plot(model, Path(args.plot)):
        print(f"  plot written to {args.plot}")

    all_pass = beats_all and calibrated and monotonic and not problems
    print("\n" + "=" * 66)
    print(f"PHASE 3 ACCEPTANCE: {'ALL CRITERIA PASS' if all_pass else 'NOT ALL CRITERIA MET'}")
    print("=" * 66)
    return 0 if all_pass else 1


def write_plot(model: FittedWinProb, path: Path) -> bool:
    """Plot the fitted curve against both baselines, by clock and rating."""
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    evals = list(range(-1000, 1001, 25))
    pawns = [e / 100 for e in evals]
    lichess, stockfish = LichessFormula(), StockfishWDL()

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.5), sharey=True)

    ax = axes[0]
    for clock, colour in zip(
        (5.0, 15.0, 60.0, 300.0, 1800.0),
        ("#d62728", "#ff7f0e", "#2ca02c", "#1f77b4", "#9467bd"),
        strict=False,
    ):
        ax.plot(
            pawns,
            [model.predict(e, 1400, 1400, clock, clock) for e in evals],
            color=colour,
            linewidth=1.8,
            label=f"clock {clock:g}s",
        )
    ax.set_title("fitted curve by clock (both players 1400)")

    ax = axes[1]
    for rating, colour in zip(
        CHECK_RATINGS,
        ("#8c564b", "#d62728", "#ff7f0e", "#2ca02c", "#1f77b4", "#9467bd"),
        strict=False,
    ):
        ax.plot(
            pawns,
            [model.predict(e, rating, rating, 300.0, 300.0) for e in evals],
            color=colour,
            linewidth=1.8,
            label=f"rating {rating}",
        )
    ax.set_title("fitted curve by rating (both clocks 300s)")

    for ax in axes:
        ax.plot(pawns, [lichess.predict(e) for e in evals], "k--", linewidth=2, label="Lichess")
        ax.plot(
            pawns,
            [stockfish.predict(e) for e in evals],
            ":",
            color="crimson",
            linewidth=2,
            label="Stockfish WDL",
        )
        ax.set_xlabel("evaluation (pawns, side-to-move POV)")
        ax.grid(alpha=0.3)
        ax.axhline(0.5, color="grey", linewidth=0.5)
        ax.axvline(0, color="grey", linewidth=0.5)
        ax.set_ylim(0, 1)
        ax.legend(fontsize=8, loc="upper left")
    axes[0].set_ylabel("expected score (win + ½·draw)")

    fig.suptitle("Fitted human win-probability curve vs baselines (Plan 001 Phase 3)")
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=140)
    return True


if __name__ == "__main__":
    raise SystemExit(main())
