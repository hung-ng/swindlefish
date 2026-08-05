"""Emit golden predictions for the TypeScript port of the fitted curve.

The TS port in `web/review/src/model/` is a hand-written reimplementation of
`winprob/fit.py`. A reimplementation that is never compared against the original
is a silent-divergence machine: a wrong sign or a missed clamp still produces
plausible probabilities. These goldens make the comparison a test.

The grid deliberately includes the regions plan 013 §3a identified as where the
curve earns its keep — very low clocks, asymmetric clocks, rating gaps — plus the
clamp boundaries, where an off-by-one in the port would otherwise hide.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from swindlefish.winprob.fit import FitResult, build_features, predict
from swindlefish.winprob.model import DEFAULT_COEFFICIENTS_PATH

OUT_PATH = Path("web/shared/src/model/goldens.json")

EVALS = [-10000, -1000, -450, -120, 0, 35, 120, 450, 1000, 10000]
RATINGS = [900, 1300, 1600, 2100]
CLOCKS = [0.0, 3.0, 9.0, 28.0, 95.0, 300.0, 1800.0]


def main() -> None:
    result = FitResult.from_json(DEFAULT_COEFFICIENTS_PATH)
    coefficients = np.asarray(result.coefficients, dtype=np.float64)
    intercept = float(result.intercept)

    rows = []
    for eval_cp in EVALS:
        for stm_rating in RATINGS:
            for opp_rating in RATINGS:
                for stm_clock in CLOCKS:
                    for opp_clock in CLOCKS:
                        # Mate only where the eval is a mate score. A mate flag on a
                        # +35cp row is not a position that can exist, and pinning
                        # nonsense would make the goldens harder to reason about.
                        mate_flags = (False, True) if abs(eval_cp) == 10000 else (False,)
                        for is_mate in mate_flags:
                            rows.append(
                                (eval_cp, stm_rating, opp_rating, stm_clock, opp_clock, is_mate)
                            )

    arr = np.array(rows, dtype=np.float64)
    features = build_features(
        arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4], arr[:, 5].astype(bool)
    )
    scores = predict(features, coefficients, intercept)

    cases = [
        {
            "evalCp": int(row[0]),
            "stmRating": int(row[1]),
            "oppRating": int(row[2]),
            "stmClock": float(row[3]),
            "oppClock": float(row[4]),
            "isMate": bool(row[5]),
            "expected": float(score),
        }
        for row, score in zip(rows, scores, strict=True)
    ]

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(
        json.dumps(
            {
                "source": "scripts/generate_winprob_goldens.py",
                "coefficients": result.coefficients,
                "intercept": result.intercept,
                "cases": cases,
            },
            indent=2,
        )
    )
    print(f"wrote {len(cases)} cases to {OUT_PATH}")


if __name__ == "__main__":
    main()
