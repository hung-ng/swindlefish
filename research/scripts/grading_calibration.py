"""Choose an adjustment on October, before opening the November score report."""

import json
from pathlib import Path

import numpy as np
import polars as pl
from fit_v6 import load
from fit_v61 import OUT, played
from sample_v6 import CAL, TEST
from sample_v6 import ROOT as V6
from sample_v61 import ROOT as V61
from scipy.special import expit, logit
from score_replay_v62 import digest
from validate_v5 import compare
from validate_v6 import align

from swindlefish.winprob.fit import max_calibration_error, reliability
from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import forecasts

PLAN = Path("docs/grading-calibration.md")
SELECTION = Path("docs/grading-selection.json")
BASE = "unchanged"
KINDS = ("temperature", "segments", "context")


def design(f, score, kind):
    z = logit(np.clip(score, 1e-8, 1 - 1e-8))
    parts = [np.ones(len(z))]
    prior, bounds = [0], [(-0.5, 0.5)]
    if kind == "temperature":
        parts.append(z)
    elif kind in ("segments", "context"):
        parts.extend([z.clip(-1.5, 1.5), np.minimum(z + 1.5, 0), np.maximum(z - 1.5, 0)])
    else:
        raise ValueError(kind)
    prior.extend([1] * (len(parts) - 1))
    bounds.extend([(0.4, 2.5)] * (len(parts) - 1))
    if kind == "context":

        def col(key):
            return f[key].to_numpy().astype(float)

        us, them = col("stm_rating"), col("opp_rating")
        parts.extend(
            [
                (us - them) / 400,
                np.tanh(col("stm_clock") / 10) - np.tanh(col("opp_clock") / 10),
                (us + them - 3200) / 800,
                np.minimum(col("ply") / 100, 1),
                np.minimum(col("stm_legal_moves") / 40, 1),
                col("in_check"),
            ]
        )
        prior.extend([0] * 6)
        bounds.extend([(0, 0.5)] * 2 + [(-0.5, 0.5)] * 4)
    return np.column_stack(parts), prior, bounds


def adjust(frame, p, kind, weights):
    if kind == BASE:
        return p
    x, _, _ = design(frame, p, kind)
    return np.clip(
        expit(x @ weights),
        np.where(frame["can_lose"], 0.0, 0.5),
        np.where(frame["can_win"], 1.0, 0.5),
    )


def weights(frame):
    return 1.0 / frame.select(pl.len().over("site")).to_series().to_numpy()


def metrics(frame, y, before, after):
    result = compare(frame, y, before, after, weights(frame))
    return dict(
        games=result["games"],
        turns=len(frame),
        game_loss=result["candidate"],
        change=result["delta"],
        interval=result["ci"],
        worst_pp=max_calibration_error(reliability(y, after)),
    )


def choose(runs):
    return min(
        (k for k, v in runs.items() if v["worst_pp"] <= runs[BASE]["worst_pp"]),
        key=lambda k: runs[k]["game_loss"],
    )


def fit():
    frozen = json.loads(Path("docs/v61-freeze.json").read_text())["files"]
    if digest(OUT) != frozen[str(OUT)]:
        raise ValueError("Changed scoring weights")
    bundle = json.loads(OUT.read_text())
    train = align(played(load([CAL], folder=V61 / "calibrate")))
    dev = align(played(load([TEST], folder=V6 / "d12-k10-n100-classical")))
    if not set(train["site"]).isdisjoint(dev["site"]) or any(
        f["site"].n_unique() != 800 for f in (train, dev)
    ):
        raise ValueError("Incomplete or overlapping development data")
    p, q = (forecasts(bundle, f)[0] for f in (train, dev))
    params = {BASE: []}
    w = weights(train)
    w /= w.mean()
    for kind in KINDS:
        x, prior, bounds = design(train, p, kind)
        params[kind] = regularized(
            x, train["result"].to_numpy(), prior, bounds, penalty=100, weights=w
        )
    scores = {
        k: metrics(dev, dev["result"].to_numpy(), q, adjust(dev, q, k, a))
        for k, a in params.items()
    }
    return dict(
        protocol=digest(PLAN),
        model=digest(OUT),
        fit_month=CAL,
        selection_month=TEST,
        training_games=train["site"].n_unique(),
        training_turns=len(train),
        params=params,
        october=scores,
        selected=choose(scores),
    )


if __name__ == "__main__":
    report = fit()
    if SELECTION.exists() and json.loads(SELECTION.read_text()) != report:
        raise ValueError("Selection already exists. Compare the fit before changing it.")
    SELECTION.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(report["selected"], report["october"])
