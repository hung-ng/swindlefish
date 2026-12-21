"""Separate remaining-time effects on played scores from the risk of not moving."""

import json

import numpy as np
import polars as pl
from clock_v62 import MODEL as SHORT
from clock_v62 import panel
from fit_v61 import played
from next_score import MODEL, classical, game_weights, paired, save, separate
from sample_v6 import CAL, TEST
from sample_v61 import MONTH
from scipy.special import expit, logit

from swindlefish.winprob.clock_v62 import boundary, clock_risk
from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import bounded, logits


def masks(f):
    clock, inc, legal, check = (
        f[k].to_numpy() for k in ("stm_clock", "increment", "stm_legal_moves", "in_check")
    )
    return dict(
        forced=legal == 1,
        check_with_choice=(check > 0) & (legal > 1),
        low_no_increment=(clock < 3) & (inc == 0),
        low_increment=(clock < 3) & (inc > 0),
        zero=clock == 0,
        all=np.ones(len(clock), bool),
    )


def score_matrix(f, z):
    def clock(side):
        t = f[side + "_clock"].to_numpy()
        return np.clip(1 - t / 10, 0, 1)

    own, opp = clock("stm"), clock("opp")
    inc = (f["increment"].to_numpy() > 0).astype(float)
    forced = masks(f)["forced"].astype(float)
    check = masks(f)["check_with_choice"].astype(float)
    return np.c_[z, forced, check, own, opp, own * inc, opp * inc, forced * own, check * own]


def flag_matrix(f, q):
    clock = f["stm_clock"].to_numpy()
    inc = (f["increment"].to_numpy() > 0).astype(float)
    zero = (clock == 0).astype(float)
    g = masks(f)
    return np.c_[
        logit(np.clip(q, 1e-7, 1 - 1e-7)),
        np.ones(len(f)),
        inc,
        zero,
        inc * zero,
        g["forced"],
        g["check_with_choice"],
    ]


def estimate(f, x, target):
    w = game_weights(f)
    n = x.shape[1] - 1
    # Keep the original log odds as an offset, with no global slope change.
    return regularized(
        x,
        f[target].to_numpy().astype(float),
        [1] + [0] * n,
        [(1, 1)] + [(-0.6, 0.6)] * n,
        penalty=35,
        weights=w / w.mean(),
    )


def groups(f, p, q, target="result"):
    out = {}
    for k, mask in masks(f).items():
        if mask.any():
            g = f.filter(mask)
            item = paired(g, p[mask], q[mask], target)
            out[k] = {name: item[name] for name in ("games", "rows", "delta", "ci")}
            out[k]["turn"] = {
                name: item["turn"][name] for name in ("delta", "ci", "bias", "reference_bias")
            }
            out[k]["mean_target"] = float(g[target].mean())
    return out


def evaluate_scores(f, weights):
    z = logits(MODEL, f)
    x = score_matrix(f, z)
    p, q = bounded(f, z), bounded(f, x @ weights)
    return groups(f, p, q)


def flag_probabilities(f, short, weights):
    p = clock_risk(MODEL, short, f)
    q = np.maximum(boundary(MODEL, f), expit(flag_matrix(f, p) @ weights))
    return p, q


def live(f, p, flags):
    return p * (1 - flags) + 0.5 * (~f["can_lose"].to_numpy()) * flags


def run():
    full = classical()
    train = full["september"]
    score = estimate(train, score_matrix(train, logits(MODEL, train)), "result")
    short = json.loads(SHORT.read_text())
    sept, _ = panel([CAL])
    october, _ = panel([TEST])
    parts = [panel([MONTH], sample=s) for s in ("deep", "extension")]
    separate(sept, october, parts[0][1], parts[1][1], full["november"])
    november = pl.concat([p[0] for p in parts])
    if sum(len(p[1]) for p in parts) != 24000:
        raise ValueError("Incomplete November clock panel")
    flag = estimate(sept, flag_matrix(sept, clock_risk(MODEL, short, sept)), "flagged")
    result = dict(
        score_weights=score,
        flag_weights=flag,
        training=dict(played=len(train), flag_turns=len(sept)),
        played={k: evaluate_scores(full[k], score) for k in ("october", "november")},
        low_played=evaluate_scores(played(november), score),
    )
    result["timeouts"] = {
        k: groups(f, *flag_probabilities(f, short, flag), "flagged")
        for k, f in [("october", october), ("november", november)]
    }
    z = logits(MODEL, november)
    p, q = flag_probabilities(november, short, flag)
    base = bounded(november, z)
    fixed = bounded(november, score_matrix(november, z) @ score)
    result["live"] = {
        k: paired(november, live(november, base, p), live(november, g, h))
        for k, g, h in [("score_only", fixed, p), ("flags_only", base, q), ("both", fixed, q)]
    }
    save("time", result)


if __name__ == "__main__":
    run()
