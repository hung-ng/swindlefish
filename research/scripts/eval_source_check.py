"""Curve v4: does the source of the evals change how well a curve scores?

Pairs rows built from the same Lichess games and plies twice: once from Lichess's
own `%eval` annotations, once re-scored by `rescore_games.py` at the app's depth 12.
Every curve is scored on both, so any difference comes from the evals alone. A
model with a source flag (`is_chesscom` or `eval_d12`) is scored with it off and on.

Usage (from the repo root):
    uv run python research/scripts/eval_source_check.py \
        --lichess 'data/rows_v4_test/*.parquet' --rescored 'data/rows_v4_d12/test/*.parquet' \
        --models data/v4_models/deploy_big.pkl --out data/eval_source_report.json
"""

from __future__ import annotations

import argparse
import glob
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fit_v3_gates import calibration_block  # noqa: E402

KEY = ["site", "ply"]


def _load(pattern: str) -> pl.DataFrame:
    paths = sorted(p for part in pattern.split() for p in glob.glob(part))
    return pl.concat([pl.read_parquet(p) for p in paths], how="vertical_relaxed")


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-z))


FLAGS = ("is_chesscom", "eval_d12")


def _predict(entry: dict, frame: pl.DataFrame, flag: float) -> np.ndarray:
    """Score with the model's source flag (whichever it has) set to `flag`."""
    frame = frame.with_columns(pl.lit(flag).cast(pl.Float32).alias(f) for f in FLAGS)
    x = frame.select(entry["features"]).to_numpy().astype(np.float64)
    return entry["model"].predict_proba(x)[:, 1]


def _summary(frame: pl.DataFrame, p: np.ndarray) -> dict:
    block = calibration_block(
        frame.rename({"eval_scalar": "eval_cp"}), frame["result"].to_numpy(), p
    )
    return {
        "log_loss": block["log_loss"],
        "worst_decile_pp": block["worst_decile_pp"],
        "deciles": block["deciles"],
        "region_bars": {k: v["residual_pp"] for k, v in block["region_bars"].items()},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lichess", required=True)
    parser.add_argument("--rescored", required=True)
    parser.add_argument("--models", nargs="*", type=Path, default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    rescored = _load(args.rescored)
    lichess = _load(args.lichess).join(rescored.select(KEY), on=KEY, how="semi")
    rescored = rescored.join(lichess.select(KEY), on=KEY, how="semi")
    lichess, rescored = lichess.sort(KEY), rescored.sort(KEY)
    assert lichess.select(KEY).equals(rescored.select(KEY))
    assert (lichess["result"] == rescored["result"]).all()

    shift = rescored["eval_scalar"].to_numpy() - lichess["eval_scalar"].to_numpy()
    both = ~(lichess["is_mate"].to_numpy() | rescored["is_mate"].to_numpy()).astype(bool)
    out: dict = {
        "rows": lichess.height,
        "games": lichess["site"].n_unique(),
        "eval_shift_cp": {
            "median_abs": float(np.median(np.abs(shift[both]))),
            "mean": float(shift[both].mean()),
        },
        "curves": {},
    }
    models = {path.stem: pickle.load(path.open("rb")) for path in args.models}
    scorers = {"v34": lambda f: _sigmoid(f["v34_logit"].to_numpy())}
    for name, entry in models.items():
        flags = (0.0, 1.0) if set(FLAGS) & set(entry["features"]) else (0.0,)
        for flag in flags:
            label = f"{name}_flag{int(flag)}" if len(flags) > 1 else name
            scorers[label] = lambda f, e=entry, g=flag: _predict(e, f, g)
    for name, scorer in scorers.items():
        out["curves"][name] = {
            "lichess_evals": _summary(lichess, scorer(lichess)),
            "depth12_evals": _summary(rescored, scorer(rescored)),
        }
        a = out["curves"][name]["lichess_evals"]
        b = out["curves"][name]["depth12_evals"]
        print(
            f"{name}: Lichess evals {a['log_loss']:.5f} ({a['worst_decile_pp']:.2f}pp), "
            f"depth 12 {b['log_loss']:.5f} ({b['worst_decile_pp']:.2f}pp)",
            file=sys.stderr,
        )
    args.out.write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
