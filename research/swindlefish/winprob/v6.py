"""V6 expected points and outcomes with positive calibration slopes."""

from __future__ import annotations

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from swindlefish.winprob.v5 import FEATURES, base_logits, design, evaluate

# Only two preceding evaluations are available on every sampled sequence.
OMIT = {"ev_lag4", "ev_lag8", "ev_min10", "ev_max10", "ev_std10", "ev_max_drop10"}
BOARD = tuple(k for k in FEATURES if k not in OMIT) + ("gap",)


def regularized(x, y, prior, bounds, penalty=10, *, weights=None):
    """Shrink to a known forecast, especially for small calibration groups."""
    prior = np.array(prior, dtype=float)

    def loss(w):
        z = x @ w
        dev = w - prior
        errors = np.logaddexp(0, z) - y * z
        residuals = expit(z) - y
        if weights is not None:
            errors *= weights
            residuals *= weights
        return errors.sum() + penalty * (dev @ dev), x.T @ residuals + 2 * penalty * dev

    r = minimize(loss, prior, method="L-BFGS-B", jac=True, bounds=bounds)
    if not r.success:
        raise ValueError(r.message)
    return r.x.tolist()


def calibrate_logit(z, y, penalty=5):
    return regularized(np.c_[z, np.ones(len(z))], y, [1, 0], [(0.1, 4), (-4, 4)], penalty)


def calibrate_score(f, z):
    # Rating gap already enters the trees. Allow extra strength at either
    # endpoint of the game, without reversing the direction of the effect.
    return regularized(
        design(f, z),
        f["result"].to_numpy(),
        [1, 1, 0, 0, 0, 0],
        [(0.2, 3)] * 2 + [(0, 3)] * 3 + [(-1, 1)],
    )


def probability(z, weights):
    scale, bias = weights
    return expit(scale * z + bias)


def forecasts(bundle, f, site="lichess"):
    c = bundle[site]
    z = base_logits(bundle["score"], f)
    p = expit(design(f, z) @ c["score"])
    win = f["can_win"].to_numpy()
    lose = f["can_lose"].to_numpy()
    p = np.clip(p, np.where(lose, 0.0, 0.5), np.where(win, 1.0, 0.5))
    cap = 2 * np.minimum(p, 1 - p)
    draw = probability(evaluate(bundle["draw"], f), c["draw"])
    d = np.where(win & lose, np.minimum(draw, cap), cap)
    risk = probability(evaluate(bundle["flag"], f), c["flag"])
    live = p * (1 - risk) + 0.5 * risk * (~lose)
    return p, d, risk, live
