"""Export Python predictions for the TypeScript win probability tests.

The grids cover low and asymmetric clocks, rating gaps, mate scores and the
evaluation clamp. Each case uses the same index across all columns.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from itertools import product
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

MODEL_DIR = Path("app/src/model")
OUT_PATH = MODEL_DIR / "fixtures/goldens.json"
V34_OUT_PATH = MODEL_DIR / "fixtures/goldensV34.json"
INPUT_FIELDS = ("evalCp", "stmRating", "oppRating", "stmClock", "oppClock", "isMate")
V34_FEATURE_SET = "v3_flag_inc_r"

EVALS = [-10000, -1000, -450, -120, 0, 35, 120, 450, 1000, 10000]
RATINGS = [900, 1300, 1600, 2100]
CLOCKS = [0.0, 3.0, 9.0, 28.0, 95.0, 300.0, 1800.0]


def _grid(evals, ratings, clocks, time_controls=((),)) -> list[tuple]:
    # v2 omits the time control. Only the two mate scores allow either mate flag.
    rows = []
    for cp, stm, opp, stm_clock, opp_clock, control in product(
        evals, ratings, ratings, clocks, clocks, time_controls
    ):
        flags = (False, True) if abs(cp) == 10000 else (False,)
        for mate in flags:
            rows.append((cp, stm, opp, stm_clock, opp_clock, mate, *control))
    return rows


def _write_predictions(
    path: Path, metadata: dict, fields: tuple[str, ...], rows: list[tuple], scores: np.ndarray
) -> None:
    if scores.shape != (len(rows),):
        raise ValueError("Expected one prediction per input")
    # Transpose the original inputs so integer ratings and boolean flags keep their types.
    inputs = zip(*rows, strict=True)
    columns = {field: list(values) for field, values in zip(fields, inputs, strict=True)}
    document = {**metadata, "cases": columns}
    # The grading study recorded the exact bytes, including platform-specific rounding.
    if path.is_file():
        previous = json.loads(path.read_bytes())
        recorded = previous["cases"].pop("expected")
        if (
            previous == document
            and len(recorded) == len(rows)
            and np.allclose(recorded, scores, rtol=0, atol=1e-15)
        ):
            print(f"kept {len(rows)} matching cases in {path}")
            return

    columns["expected"] = scores.tolist()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document, separators=(",", ":"), allow_nan=False) + "\n")
    print(f"wrote {len(rows)} cases to {path}")


def write_v2(coefficients: list[float], intercept: float) -> None:
    rows = _grid(EVALS, RATINGS, CLOCKS)
    arr = np.array(rows, dtype=np.float64)
    features = build_features(
        arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4], arr[:, 5].astype(bool)
    )
    scores = predict(features, np.asarray(coefficients, dtype=np.float64), intercept)
    metadata = {
        "source": "research/scripts/generate_winprob_goldens.py",
        "coefficients": coefficients,
        "intercept": intercept,
    }
    _write_predictions(OUT_PATH, metadata, INPUT_FIELDS, rows, scores)


V34_EVALS = [-10000, -1000, -450, -120, 0, 120, 450, 1000, 10000]
V34_RATINGS = [900, 1600, 2100]
V34_CLOCKS = [0.0, 2.0, 7.0, 95.0, 400.0]
V34_TIME_CONTROLS = [(0, 1), (60, 0), (180, 0), (180, 2), (600, 5)]


def restore_grading() -> None:
    """Restore both original fixtures required by the December grading study."""
    frozen = json.loads(Path("docs/grading-freeze.json").read_bytes())["files"]
    pending = {}
    for compact, indent in ((OUT_PATH, 2), (V34_OUT_PATH, 1)):
        original = MODEL_DIR / compact.name
        document = json.loads(compact.read_bytes())
        columns = document["cases"]
        document["cases"] = [
            dict(zip(columns, row, strict=True)) for row in zip(*columns.values(), strict=True)
        ]
        data = json.dumps(document, indent=indent, allow_nan=False).encode()
        if hashlib.sha256(data).hexdigest() != frozen[original.as_posix()]:
            raise ValueError(f"{compact} differs from the December study")
        if not original.exists():
            pending[original] = data
        elif original.read_bytes() != data:
            raise ValueError(f"Refusing to replace a different fixture at {original}")

    # Check both fixtures before writing either one.
    for original, data in pending.items():
        with original.open("xb") as out:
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

    rows = _grid(V34_EVALS, V34_RATINGS, V34_CLOCKS, V34_TIME_CONTROLS)
    arr = np.array(rows, dtype=np.float64)
    features = build_features(
        arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3], arr[:, 4], arr[:, 5].astype(bool),
        feature_set=V34_FEATURE_SET, base_seconds=arr[:, 6], increment=arr[:, 7],
    )  # fmt: skip
    scores = predict_guarded(features, coefficients, intercept, V34_FEATURE_SET)
    metadata = {
        "source": "research/scripts/generate_winprob_goldens.py --v34",
        "featureSet": V34_FEATURE_SET,
        "featureNames": list(fit["feature_names"]),
        "coefficients": fit["coefficients"],
        "intercept": fit["intercept"],
    }
    fields = (*INPUT_FIELDS, "baseSeconds", "increment")
    _write_predictions(V34_OUT_PATH, metadata, fields, rows, scores)


FEATURES_OUT_PATH = MODEL_DIR / "featureGoldens.json"
FEATURE_EVALS = [-10000, -450, 0, 120, 1000, 10000]
FEATURE_RATINGS = [400, 1600, 3200]
FEATURE_CLOCKS = [0.0, 2.0, 7.0, 400.0]
FEATURE_TIME_CONTROLS = [(0, 1), (60, 0), (180, 2), (600, 5)]


def main_features(feature_set: str) -> None:
    """Feature vectors, not predictions: pins the TS feature port before any refit."""
    rows = _grid(FEATURE_EVALS, FEATURE_RATINGS, FEATURE_CLOCKS, FEATURE_TIME_CONTROLS)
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
                "inputs": rows,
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
    mode.add_argument(
        "--restore-grading", "--restore-v34", action="store_true", help=restore_grading.__doc__
    )
    args = parser.parse_args()
    if args.features:
        main_features(args.features)
    elif args.v34:
        main_v34(args.v34)
    elif args.restore_grading:
        restore_grading()
    else:
        result = FitResult.from_json(DEFAULT_COEFFICIENTS_PATH)
        write_v2(result.coefficients, result.intercept)
