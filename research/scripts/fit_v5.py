"""Train the experimental board, draw and flag models, then calibrate for each site."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import polars as pl
from sample_v5 import ROOT
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.ensemble import HistGradientBoostingClassifier

from swindlefish.winprob.trees import export_model
from swindlefish.winprob.v5 import CLOCK, FEATURES, MONOTONE, base_logits, design, matrix

TRAIN = ["d8-single-h2-n150-2026-04", "d8-single-h2-n150-2026-07"]
OUTPUT = Path("app/src/model/modelV5.json")


def classifier(f, names, y, iterations, leaves, monotone, minimum=250):
    x = matrix(f, names)
    # Draws supply equal weight to the two classes of the expected-points model.
    draw = y == 0.5
    target = np.r_[y == 1, np.ones(draw.sum(), dtype=bool)]
    model = HistGradientBoostingClassifier(
        learning_rate=0.08,
        max_iter=iterations,
        max_leaf_nodes=leaves,
        min_samples_leaf=minimum,
        l2_regularization=6,
        early_stopping=False,
        monotonic_cst=[monotone.get(k, 0) for k in names],
        random_state=5,
    )
    model.fit(
        np.vstack([x, x[draw]]),
        target,
        sample_weight=np.r_[np.where(draw, 0.5, 1.0), np.full(draw.sum(), 0.5)],
    )
    return export_model(model, names, digits=10)


def calibrate(frame, z):
    x = design(frame, z)
    y = frame["result"].to_numpy()
    # Pool the phase slopes weakly toward equal scale. Both endpoints must stay positive.
    prior = np.array([1.0, 1.0, 1.0, 0.6, 0.0, 0.0])

    def loss(w):
        a = x @ w
        delta = w - prior
        return (np.logaddexp(0, a) - a * y).sum() + 10 * (delta @ delta), x.T @ (
            expit(a) - y
        ) + 20 * delta

    fit = minimize(
        loss,
        prior,
        method="L-BFGS-B",
        jac=True,
        bounds=[(0.1, 3)] * 2 + [(0.35, 4)] * 2 + [(-0.35, 1), (-1, 1)],
    )
    if not fit.success:
        raise ValueError(fit.message)
    return fit.x.tolist()


def load_train():
    return pl.concat(
        [pl.read_parquet(ROOT / (k + ".parquet")) for k in TRAIN], how="vertical_relaxed"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    base = pl.read_parquet(ROOT / "base-*.parquet", columns=[*FEATURES, "result", "site"])
    if len(list(ROOT.glob("base-*.parquet"))) != 9:
        raise ValueError("Missing tagged months")
    fit = load_train().filter(~pl.col("flagged"))
    chess = pl.read_parquet(ROOT / "chess-fit.parquet").filter(~pl.col("flagged"))
    if not set(fit["site"]).isdisjoint(base["site"]):
        raise ValueError("overlapping calibration games")
    print(
        "tagged, unfiltered and Chess.com training positions",
        len(base),
        len(fit),
        len(chess),
        flush=True,
    )
    score = classifier(base, FEATURES, base["result"].to_numpy(), 360, 95, MONOTONE)
    print("finished expected points", flush=True)
    draw = classifier(base, FEATURES, base["result"].to_numpy() == 0.5, 100, 31, {})
    turns = pl.concat(
        [pl.read_parquet(ROOT / (k + ".turns.parquet")) for k in TRAIN], how="vertical_relaxed"
    )
    flag = classifier(
        turns, CLOCK, turns["flagged"].to_numpy(), 60, 15, {"stm_clock": -1, "opp_clock": 1}, 100
    )
    bundle = {
        "opening": json.loads((ROOT / "opening.json").read_text()),
        "score": score,
        "draw": draw,
        "flag": flag,
    }
    for site, frame in [("lichess", fit), ("chesscom", chess)]:
        bundle[site] = calibrate(frame, base_logits(score, frame))
        print(site, bundle[site])
    args.output.write_text(json.dumps(bundle, allow_nan=False, separators=(",", ":")))
    print(args.output, args.output.stat().st_size)


if __name__ == "__main__":
    main()
