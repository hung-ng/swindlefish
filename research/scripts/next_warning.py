"""Check whether fitting to a different search label helps the warning."""

import numpy as np
from grading_search import november
from next_judge import NAMES, outcomes, pick, reference
from next_mistakes import checked_sample
from next_policy import by_game, interval
from next_policy_clock import matrix
from next_policy_data import identity
from next_score import save
from scipy.special import expit, logit

from swindlefish.winprob.v6 import regularized


def designs(trial, costs, predictions):
    base = np.c_[logit(np.clip(trial, 1e-5, 1 - 1e-5)), np.ones(len(costs))]
    out = {"scale": base}
    for name, p in predictions.items():
        missing = np.sqrt((p * (costs < 0)).sum(axis=1))
        risk = np.sqrt((p * (costs > 0.05)).sum(axis=1))
        out[name + "_omitted"] = np.c_[base, missing]
        out[name] = np.c_[base, missing, risk]
    return out


def run():
    rows, source = checked_sample()
    indices = pick(rows)
    y = outcomes(rows, indices, source).astype(float)
    costs, trial = reference(rows, indices)
    probs = {k: matrix(k, rows, "november", source)[indices] for k in NAMES}
    windows = {identity(g["site"]): g["window"] for g in november()}
    ids = np.array([rows[i]["game"] for i in indices])
    fit = np.array([windows[game] < 4 for game in ids])
    if not set(ids[fit]).isdisjoint(ids[~fit]):
        raise ValueError("Overlapping games")
    train, counts = np.unique(ids[fit], return_inverse=True)
    test, groups = np.unique(ids[~fit], return_inverse=True)
    w = 1 / np.bincount(counts)[counts]
    p = {"trial": trial[~fit]}
    weights = {}
    for k, x in designs(trial, costs, probs).items():
        n = x.shape[1] - 1
        weights[k] = regularized(
            x[fit],
            y[fit],
            [1] + [0] * n,
            [(0.25, 2)] + [(-3, 3)] * n,
            penalty=5,
            weights=w / w.mean(),
        )
        p[k] = expit(x[~fit] @ weights[k])
    truth = y[~fit]
    losses = {k: by_game(groups, (v - truth) ** 2) for k, v in p.items()}
    report = dict(
        fit=len(train),
        test=len(test),
        turns=len(truth),
        rate=by_game(groups, truth).mean(),
        weights=weights,
        models={},
    )
    for k, loss in losses.items():
        report["models"][k] = dict(
            rate=by_game(groups, p[k]).mean(),
            brier=loss.mean(),
            vs_scale=interval(loss - losses["scale"]),
            vs_trial=interval(loss - losses["trial"]),
            vs_maia=interval(loss - losses["maia"]),
        )
        if k in NAMES:
            report["models"][k]["vs_omission"] = interval(loss - losses[k + "_omitted"])
    save("warning", report)


if __name__ == "__main__":
    run()
