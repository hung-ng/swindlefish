"""Clock-sensitive calibration for forecasts of expected points."""

from __future__ import annotations

import numpy as np
from scipy.special import expit

from swindlefish.winprob.v5 import base_logits, design, evaluate
from swindlefish.winprob.v6 import probability, regularized

# One slope in the middle and a slope for each tail. As the leader gains
# time, the tail can get steeper. The other inputs stay fixed in clock comparisons.
IDENTITY = [1, 1, 1, 0, 0, 0, 0, 0]
BOUNDS = [(0.25, 2.5)] * 3 + [(0, 2), (0, 2), (0, 1), (0, 1), (-0.5, 0.5)]


def correction(frame, logits):
    plus = np.maximum(logits - 1.5, 0)
    minus = np.minimum(logits + 1.5, 0)
    own = np.clip(frame["stm_clock"].to_numpy() / 15, 0, 1)
    other = np.clip(frame["opp_clock"].to_numpy() / 15, 0, 1)
    return np.column_stack(
        [
            np.clip(logits, -1.5, 1.5),
            plus,
            minus,
            plus * own,
            minus * other,
            own - other,
            frame["ev_cp"].to_numpy() / 400,
            np.ones(len(frame)),
        ]
    )


def fit_correction(frame, z, prior=IDENTITY, penalty=35):
    return regularized(correction(frame, z), frame["result"].to_numpy(), prior, BOUNDS, penalty)


def bounded(f, z):
    return np.clip(expit(z), np.where(f["can_lose"], 0.0, 0.5), np.where(f["can_win"], 1.0, 0.5))


def logits(bundle, f, site="lichess"):
    c = bundle[site]
    first = design(f, base_logits(bundle["score"], f)) @ c["score"]
    return correction(f, first) @ c["correction"] if "correction" in c else first


def forecasts(bundle, f, site="lichess"):
    c = bundle[site]
    p = bounded(f, logits(bundle, f, site))
    draw = probability(evaluate(bundle["draw"], f), c["draw"])
    cap = 2 * np.minimum(p, 1 - p)
    can_lose = f["can_lose"].to_numpy()
    d = np.where(f["can_win"].to_numpy() & can_lose, np.minimum(draw, cap), cap)
    flag = probability(evaluate(bundle["flag"], f), c["flag"])
    live = p * (1 - flag) + 0.5 * flag * (~can_lose)
    return p, d, flag, live
