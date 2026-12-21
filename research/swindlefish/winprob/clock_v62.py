"""Conditional timeout risk on a Lichess turn, given all earlier moves."""

from __future__ import annotations

import numpy as np
import polars as pl

from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v6 import probability


def baseline(bundle, frame):
    return probability(evaluate(bundle["flag"], frame), bundle["lichess"]["flag"])


def boundary(bundle, frame):
    return baseline(bundle, frame.with_columns(pl.lit(3.0).alias("stm_clock")))


def short_risk(specialist, frame, floor):
    # Giving the mover a third second must never increase the risk of flagging.
    p = probability(evaluate(specialist["tree"], frame), specialist["calibration"])
    return np.maximum(floor, p)


def clock_risk(bundle, specialist, frame):
    """Use the v6.1 Lichess clock model outside the specialist's training range."""
    t = frame["stm_clock"].to_numpy()
    use = (t >= 0) & (t < 3) & np.isfinite(frame["opp_clock"].to_numpy())
    if specialist is None or not use.any():
        return baseline(bundle, frame)
    short = frame.filter(use)
    output = np.empty(len(frame))
    output[use] = short_risk(specialist, short, boundary(bundle, short))
    if not use.all():
        output[~use] = baseline(bundle, frame.filter(~use))
    return output
