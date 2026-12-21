"""Emit golden predictions for the TypeScript port of the fitted curve.

The TS port in `app/src/model/` is a hand-written reimplementation of
`winprob/fit.py`. A reimplementation that is never compared against the original
is a silent-divergence machine: a wrong sign or a missed clamp still produces
plausible probabilities. These goldens make the comparison a test.

The grid deliberately includes the regions where the curve earns its keep — very
low clocks, asymmetric clocks, rating gaps — plus the clamp boundaries, where an
off-by-one in the port would otherwise hide.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from swindlefish.winprob.fit import (
    FitResult,
    build_features,
    feature_names,
    predict,
    predict_guarded,
)
from swindlefish.winprob.model import DEFAULT_COEFFICIENTS_PATH

OUT_PATH = Path("app/src/model/goldens.json")
V34_OUT_PATH = Path("app/src/model/fixtures/goldensV34.json")
FROZEN_V34 = Path("app/src/model/goldensV34.json")
V34_FEATURE_SET = "v3_flag_inc_r"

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
                "source": "research/scripts/generate_winprob_goldens.py",
                "coefficients": result.coefficients,
                "intercept": result.intercept,
                "cases": cases,
            },
            indent=2,
        )
    )
    print(f"wrote {len(cases)} cases to {OUT_PATH}")


# The v3.4 grid adds the time control. It is smaller per axis than the v2 grid so
# the file stays near the v2 one in size, but keeps every boundary the port can get
# wrong: base 0 (the 15s denominator floor), the 1.5 base-fraction cap, increment 0
# against increment > 0 (the flag terms split on it), and clocks either side of the
# 5s flag scale.
V34_EVALS = [-10000, -1000, -450, -120, 0, 120, 450, 1000, 10000]
V34_RATINGS = [900, 1600, 2100]
V34_CLOCKS = [0.0, 2.0, 7.0, 95.0, 400.0]
V34_TIME_CONTROLS = [(0, 1), (60, 0), (180, 0), (180, 2), (600, 5)]


def restore_v34() -> None:
    """Restore the exact bytes recorded before the December grading study."""
    document = json.loads(V34_OUT_PATH.read_bytes())
    columns = document["cases"]
    document["cases"] = [
        dict(zip(columns, row, strict=True)) for row in zip(*columns.values(), strict=True)
    ]
    data = json.dumps(document, indent=1, allow_nan=False).encode()
    frozen = json.loads(Path("docs/grading-freeze.json").read_bytes())
    if hashlib.sha256(data).hexdigest() != frozen["files"][FROZEN_V34.as_posix()]:
        raise ValueError("The v3.4 fixture differs from the December study")
    if FROZEN_V34.exists():
        if FROZEN_V34.read_bytes() != data:
            raise ValueError(f"Refusing to replace a different fixture at {FROZEN_V34}")
        return
    with FROZEN_V34.open("xb") as out:
        out.write(data)


def main_v34(report_path: Path) -> None:
    """Goldens for Plan 001 v3.4's candidate, guaranteed predictions, from its gate report."""
    report = json.loads(report_path.read_text())
    if not report.get("guarded"):
        raise SystemExit(f"{report_path} is not a guarded (v3.4) report")
    if report.get("chosen") != V34_FEATURE_SET:
        raise SystemExit(f"{report_path} holds {report.get('chosen')!r}, not {V34_FEATURE_SET}")
    fit = report["candidate"]
    coefficients = np.asarray(fit["coefficients"], dtype=np.float64)
    intercept = float(fit["intercept"])

    rows = []
    for eval_cp in V34_EVALS:
        for stm_rating in V34_RATINGS:
            for opp_rating in V34_RATINGS:
                for stm_clock in V34_CLOCKS:
                    for opp_clock in V34_CLOCKS:
                        for base, increment in V34_TIME_CONTROLS:
                            mate_flags = (False, True) if abs(eval_cp) == 10000 else (False,)
                            for is_mate in mate_flags:
                                rows.append(
                                    (eval_cp, stm_rating, opp_rating, stm_clock, opp_clock,
                                     is_mate, base, increment)
                                )  # fmt: skip

    arr = np.array(rows, dtype=np.float64)
    features = build_features(
        arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4], arr[:, 5].astype(bool),
        feature_set=V34_FEATURE_SET, base_seconds=arr[:, 6], increment=arr[:, 7],
    )  # fmt: skip
    scores = predict_guarded(features, coefficients, intercept, V34_FEATURE_SET)
    # Store each field name once for the entire grid. Keep Python's original numeric types.
    cases = {
        "evalCp": arr[:, 0].astype(int).tolist(),
        "stmRating": arr[:, 1].astype(int).tolist(),
        "oppRating": arr[:, 2].astype(int).tolist(),
        "stmClock": arr[:, 3].tolist(),
        "oppClock": arr[:, 4].tolist(),
        "isMate": arr[:, 5].astype(bool).tolist(),
        "baseSeconds": arr[:, 6].astype(int).tolist(),
        "increment": arr[:, 7].astype(int).tolist(),
        "expected": scores.tolist(),
    }
    V34_OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    V34_OUT_PATH.write_text(
        json.dumps(
            {
                "source": "research/scripts/generate_winprob_goldens.py --v34",
                "featureSet": V34_FEATURE_SET,
                "featureNames": list(fit["feature_names"]),
                "coefficients": fit["coefficients"],
                "intercept": fit["intercept"],
                "cases": cases,
            },
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    )
    print(f"wrote {len(rows)} cases to {V34_OUT_PATH}")


FEATURES_OUT_PATH = Path("app/src/model/featureGoldens.json")
FEATURE_EVALS = [-10000, -450, 0, 120, 1000, 10000]
FEATURE_RATINGS = [400, 1600, 3200]
FEATURE_CLOCKS = [0.0, 2.0, 7.0, 400.0]
FEATURE_TIME_CONTROLS = [(0, 1), (60, 0), (180, 2), (600, 5)]


def main_features(feature_set: str) -> None:
    """Feature vectors, not predictions: pins the TS feature port before any refit."""
    rows = []
    for eval_cp in FEATURE_EVALS:
        for stm_rating in FEATURE_RATINGS:
            for opp_rating in FEATURE_RATINGS:
                for stm_clock in FEATURE_CLOCKS:
                    for opp_clock in FEATURE_CLOCKS:
                        for base, increment in FEATURE_TIME_CONTROLS:
                            mate_flags = (False, True) if abs(eval_cp) == 10000 else (False,)
                            for is_mate in mate_flags:
                                rows.append(
                                    (eval_cp, stm_rating, opp_rating, stm_clock, opp_clock,
                                     is_mate, base, increment)
                                )  # fmt: skip
    arr = np.array(rows, dtype=np.float64)
    features = build_features(
        arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4], arr[:, 5].astype(bool),
        feature_set=feature_set, base_seconds=arr[:, 6], increment=arr[:, 7],
    )  # fmt: skip
    FEATURES_OUT_PATH.write_text(
        json.dumps(
            {
                "source": f"research/scripts/generate_winprob_goldens.py --features {feature_set}",
                "featureSet": feature_set,
                "featureNames": list(feature_names(feature_set)),
                "inputs": [list(r[:5]) + [bool(r[5]), r[6], r[7]] for r in rows],
                "features": features.tolist(),
            },
            separators=(",", ":"),
        )
    )
    print(f"wrote {len(rows)} feature vectors to {FEATURES_OUT_PATH}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--v34", type=Path, metavar="REPORT", help="data/v34_report.json")
    mode.add_argument("--features", metavar="FEATURE_SET", help="e.g. v3_flag_inc_r")
    mode.add_argument("--restore-v34", action="store_true", help=restore_v34.__doc__)
    args = parser.parse_args()
    if args.features:
        main_features(args.features)
    elif args.v34:
        main_v34(args.v34)
    elif args.restore_v34:
        restore_v34()
    else:
        main()
