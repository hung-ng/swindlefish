"""Fit and check the compact predictor using classical candidate scores."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from classical_v6 import FOLDER, prepare
from fit_mistake import OUTPUT, calibrate, combine, diagnostics, learn, records, save_app
from fit_v6 import OUT
from sample_v6 import ROOT
from scipy.special import expit
from validate_v5 import compare

from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v6 import probability

BUNDLE = FOLDER / "models.json"
CAL = FOLDER / "scale.json"
LOCK = Path("docs/v6-freeze.json")


def fit():
    pos, moves = prepare("train")
    if len(pos) != pos["site"].n_unique():
        raise ValueError("Duplicate training positions")
    print(len(pos), len(moves), flush=True)
    models = learn(pos, moves)
    BUNDLE.write_text(json.dumps(models, allow_nan=False, separators=(",", ":")))


def calibrate_app():
    models = json.loads(BUNDLE.read_text())
    scale = calibrate(models, *prepare("cal12"))
    CAL.write_text(json.dumps(scale, indent=2, allow_nan=False) + "\n")
    digest = save_app(models, scale, OUTPUT)
    print(digest)


def fingerprints(paths):
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def freeze():
    meta = dict(
        files=fingerprints([OUT, OUTPUT]),
        controls=fingerprints([BUNDLE, CAL]),
        train="2026-01 to 2026-08",
        calibration="2026-09",
        test="2026-10",
        pending="2026-12",
        score_training="one line, NNUE depth 6",
        mistake_training="20 lines, classical depth 7",
        mistake_labels="one line, NNUE depth 10",
    )
    LOCK.write_text(json.dumps(meta, indent=2) + "\n")


def probabilities(model, scale, pos, moves):
    out = {}
    for name in ("base", "count", "board", "human", "compact"):
        frame = pos
        if name in ("human", "compact"):
            odds = expit(evaluate(model[name + "_policy"], moves))
            frame = combine(pos, moves, odds)
        out[name] = probability(evaluate(model[name], frame), scale[name])
    return out


def test():
    model = json.loads(BUNDLE.read_text())
    scale = json.loads(CAL.read_text())
    exported = json.loads(OUTPUT.read_text())
    if exported != dict(
        policy=model["compact_policy"], risk=model["compact"], calibration=scale["compact"]
    ):
        raise ValueError("App export differs")
    previous = json.loads((ROOT / "risk-models.json").read_text())
    old_scale = json.loads((ROOT / "risk-calibration.json").read_text())["cal12"]
    seen = set()
    out = dict(sha256=hashlib.sha256(OUTPUT.read_bytes()).hexdigest())
    for part in ("train", "cal12", "test12", "chess_mixed12"):
        ids = [row["site"] for row in records(part)]
        if not ids or len(set(ids)) != len(ids) or not seen.isdisjoint(ids):
            raise ValueError("Missing or repeated games")
        seen.update(ids)
    for split in ("test12", "chess_mixed12"):
        pos, moves = prepare(split)
        pred = probabilities(model, scale, pos, moves)
        pred["original"] = probabilities(previous, old_scale, pos, moves)["compact"]
        for label in ("drop", "deep_drop"):
            y = (pos[label].to_numpy() > 0.05).astype(float)
            rows = {
                k: compare(pos, y, pred["count"], q) | diagnostics(y, q) for k, q in pred.items()
            }
            for k in ("human", "board", "original", "base"):
                rows["vs_" + k] = compare(pos, y, pred[k], pred["compact"])
            for key, mask in [
                ("under10", pos["stm_clock"] <= 10),
                ("opening", pos["ply"] <= 10),
                ("late", pos["ply"] >= 60),
            ]:
                idx = mask.to_numpy()
                if idx.sum() >= 20:
                    rows[key] = compare(
                        pos.filter(mask), y[idx], pred["count"][idx], pred["compact"][idx]
                    )
            out[split + "_" + label] = rows
    (ROOT / "classical-risk-results.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["fit", "calibrate", "test", "freeze"])
    args = parser.parse_args()
    {"fit": fit, "calibrate": calibrate_app, "test": test, "freeze": freeze}[args.stage]()
