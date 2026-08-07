"""Per-region calibration, the instrument this plan is verified against.

Aggregate calibration is a mean over deciles of the *predicted* distribution, which
is structurally incapable of surfacing a subpopulation defined by a feature the model
cannot see. Mate rows predict ~0.13 and land in a decile dominated by the far more
numerous, well-calibrated non-mate rows near -1000cp. A 4pp error averages away, and a
14.5pp error on short-clock winning positions survived a passing gate.

Regions are fixed here rather than passed in, so the same slices are reported before
and after a refit and the comparison is like-for-like.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl

from swindlefish.winprob.fit import FitResult, build_features, predict
from swindlefish.winprob.model import DEFAULT_COEFFICIENTS_PATH

# The winning-scramble band. Chosen before the refit and not tuned afterwards: this
# is where the production curve is most wrong (-14.5pp), so it is the headline
# acceptance region and must not become a moving target.
SCRAMBLE_CLOCK_S = 10.0
WINNING_LOW_CP = 200
WINNING_HIGH_CP = 1000


@dataclass(frozen=True, slots=True)
class RegionStat:
    """Calibration within one named slice."""

    name: str
    n: int
    mean_predicted: float
    mean_actual: float
    residual_pp: float
    """Predicted minus actual, in percentage points. Positive = over-confident."""


def regions(frame: pl.DataFrame) -> dict[str, pl.Series]:
    """Named boolean masks over the frame. Fixed set, so refits stay comparable."""
    is_mate = frame["is_mate"].cast(pl.Boolean)
    eval_cp = frame["eval_cp"]
    clock = frame["stm_clock"]

    winning = (eval_cp >= WINNING_LOW_CP) & (eval_cp < WINNING_HIGH_CP) & ~is_mate
    losing = (eval_cp > -WINNING_HIGH_CP) & (eval_cp <= -WINNING_LOW_CP) & ~is_mate

    return {
        "winning_scramble": winning & (clock < SCRAMBLE_CLOCK_S),
        "winning_calm": winning & (clock >= 40.0),
        "losing_scramble": losing & (clock < SCRAMBLE_CLOCK_S),
        "mate_against": is_mate & (eval_cp < 0),
        "mate_for": is_mate & (eval_cp > 0),
        "mate_clock_30_60": is_mate & (clock >= 30.0) & (clock < 60.0),
        "mate_clock_60_180": is_mate & (clock >= 60.0) & (clock < 180.0),
        "saturated_non_mate": ~is_mate & (eval_cp.abs() >= 1000),
        "unsaturated": ~is_mate & (eval_cp.abs() < 1000),
    }


def regional_report(frame: pl.DataFrame, predictions: np.ndarray) -> list[RegionStat]:
    """Calibration per region. Empty regions are omitted rather than reported as zero."""
    actual = frame["result"].to_numpy()
    out: list[RegionStat] = []

    for name, mask in regions(frame).items():
        selected = mask.to_numpy()
        n = int(selected.sum())
        if n == 0:
            continue
        p = float(predictions[selected].mean())
        a = float(actual[selected].mean())
        out.append(
            RegionStat(
                name=name,
                n=n,
                mean_predicted=p,
                mean_actual=a,
                residual_pp=(p - a) * 100.0,
            )
        )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--positions", type=Path, default=Path("data/positions.parquet"))
    parser.add_argument("--fit", type=Path, default=DEFAULT_COEFFICIENTS_PATH)
    args = parser.parse_args()

    frame = pl.read_parquet(args.positions)
    result = FitResult.from_json(args.fit)

    features = build_features(
        frame["eval_cp"].to_numpy(),
        frame["stm_rating"].to_numpy(),
        frame["opp_rating"].to_numpy(),
        frame["stm_clock"].to_numpy().astype(np.float64),
        frame["opp_clock"].to_numpy().astype(np.float64),
        frame["is_mate"].cast(pl.Boolean).to_numpy(),
    )
    predictions = predict(
        features, np.asarray(result.coefficients, dtype=np.float64), float(result.intercept)
    )

    print(f"{'region':<20} {'n':>9} {'pred':>7} {'actual':>7} {'resid':>9}")
    for stat in sorted(regional_report(frame, predictions), key=lambda s: -abs(s.residual_pp)):
        print(
            f"{stat.name:<20} {stat.n:>9} {stat.mean_predicted:>7.4f} "
            f"{stat.mean_actual:>7.4f} {stat.residual_pp:>+8.2f}pp"
        )


if __name__ == "__main__":
    main()
