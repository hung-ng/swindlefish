"""Test human difficulty against controls with access to both candidate lists."""

from __future__ import annotations

import argparse
import json

import numpy as np
import polars as pl
from fit_classical_v6 import BUNDLE
from fit_classical_v6 import CAL as SCALES
from fit_mistake import combine
from fit_v6 import load
from fit_v61 import OUT, sha, write_json
from pairs_v61 import FOLDER, records
from rows_v61 import BASE, V6
from sample_v6 import CAL, TEST
from sample_v61 import MONTH, ROOT
from scipy.special import expit
from validate_v5 import compare

from swindlefish.winprob.mistake import features
from swindlefish.winprob.policy_v61 import load_policy, move_weights
from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v6 import probability, regularized
from swindlefish.winprob.v61 import bounded, logits

POLICY = ROOT / "policy" / "risk-classical.json"
POLICIES = ("compact", "maia", "grouped")
CACHE = FOLDER / "combination.json"


def inputs(rows):
    model = json.loads(BUNDLE.read_text())
    scales = json.loads(SCALES.read_text())
    new = json.loads(POLICY.read_text())
    policy = load_policy()
    contexts = []
    options = []
    maia = []
    grouped = []
    for row in rows:
        position, choices = features(row["fen"], row["moves"], row)
        contexts.append(position | dict(n=len(choices)))
        options.extend(choices)
        maia.extend(row["maia"])
        grouped.extend(move_weights(policy, row))
    pos = pl.DataFrame(contexts)
    moves = pl.DataFrame(options)
    out = {
        "cp": pos["best"].to_numpy() / 400,
        "safe": pos["safe_fraction"].to_numpy(),
        "second_drop": pos["second_drop"].to_numpy(),
        "lines": np.log(pos["n"].to_numpy()),
    }
    for name, q in [
        ("compact", expit(evaluate(model["compact_policy"], moves))),
        ("maia", np.asarray(maia)),
        ("grouped", np.asarray(grouped)),
    ]:
        aug = combine(pos, moves, q)
        tree, scale = (
            (new["tree"], new["scale"]) if name == "grouped" else (model[name], scales[name])
        )
        out[name] = probability(evaluate(tree, aug), scale)
        out[name + "_drop"] = aug["expected_drop"].to_numpy()
    return pl.DataFrame(out)


def build(rows):
    if len({row["site"] for row in rows}) != len(rows):
        raise ValueError("Only one decision per game")
    own = inputs(rows)
    ids = [i for i, r in enumerate(rows) if r["reply"]]
    x = np.zeros((len(rows), own.width))
    if ids:
        replies = inputs([rows[i]["reply"] for i in ids])
        x[ids] = replies.select(own.columns).to_numpy()
    board = pl.DataFrame({k: [r[k] for r in rows] for k in ("site", "fen", "ply")})
    return (
        board.hstack(own)
        .hstack(pl.DataFrame(x, schema=["reply_" + k for k in own.columns]))
        .with_columns(pl.Series("has_reply", np.isin(np.arange(len(rows)), ids).astype(int)))
    )


def aligned(split, features):
    month, folder = {
        "train": (CAL, BASE),
        "check": (TEST, V6 / "d12-k10-n100-classical"),
        "test": (MONTH, ROOT / "classical"),
        "browser": (MONTH, ROOT / "classical"),
    }[split]
    scores = load([month], folder=folder).filter(~pl.col("flagged"))
    keys = ["site", "fen", "ply"]
    f = features.with_columns(pl.col("ply").cast(scores.schema["ply"])).join(
        scores, on=keys, how="inner", validate="1:1", maintain_order="left"
    )
    if len(f) != len(features):
        raise ValueError("Missing before-move features")
    return f


def matrices(f, z):
    baseline = np.c_[z, np.ones(len(f))]
    columns = [
        "cp",
        "reply_cp",
        "safe",
        "reply_safe",
        "second_drop",
        "reply_second_drop",
        "lines",
        "reply_lines",
        "has_reply",
    ]
    x = np.c_[baseline, f.select(columns).to_numpy()]
    results = {"recalibrated": baseline, "search": x}
    for k in POLICIES:
        own = np.c_[f[k].to_numpy(), f[k + "_drop"].to_numpy()]
        opp = np.c_[f["reply_" + k].to_numpy(), f["reply_" + k + "_drop"].to_numpy()]
        results[k + "_own"] = np.c_[x, own]
        results[k + "_both"] = np.c_[x, own, opp]
    return results


def fit(f, z):
    models = {}
    for name, x in matrices(f, z).items():
        prior = [1.0] + [0.0] * (x.shape[1] - 1)
        bounds = [(0.3, 2.0)] + [(-3.0, 3.0)] * (x.shape[1] - 1)
        models[name] = regularized(x, f["result"].to_numpy(), prior, bounds, penalty=2)
    return models


def assess(f, z, weights):
    p = {k: bounded(f, x @ weights[k]) for k, x in matrices(f, z).items()}
    y = f["result"].to_numpy()
    out = {
        "original_to_recalibrated": compare(f, y, bounded(f, z), p["recalibrated"]),
        "recalibrated_to_search": compare(f, y, p["recalibrated"], p["search"]),
    }
    for k in POLICIES:
        own = p[k + "_own"]
        both = p[k + "_both"]
        out[k] = dict(
            search_to_own=compare(f, y, p["search"], own),
            search_to_both=compare(f, y, p["search"], both),
            own_to_both=compare(f, y, own, both),
            original_to_both=compare(f, y, bounded(f, z), both),
        )
    return out


def train():
    score = json.loads(OUT.read_text())
    training = aligned("train", pl.read_parquet(FOLDER / "train.parquet"))
    weights = fit(training, logits(score, training))
    write_json(CACHE, dict(coefficients=weights, score=sha(OUT), policy=sha(POLICY)))


def run():
    score = json.loads(OUT.read_text())
    frozen = json.loads(CACHE.read_text())
    if frozen["score"] != sha(OUT) or frozen["policy"] != sha(POLICY):
        raise ValueError("Combination inputs changed")
    weights = frozen["coefficients"]
    seen = set(pl.read_parquet(FOLDER / "train.parquet")["site"])
    out = {"fit_games": len(seen), "sha256": sha(CACHE)}
    for name in ("check", "test", "browser"):
        f = aligned(name, pl.read_parquet(FOLDER / f"{name}.parquet"))
        if not seen.isdisjoint(f["site"]):
            raise ValueError("Repeated fitting game")
        out[name] = assess(f, logits(score, f), weights)
        if name == "test":
            shared = f.select("site", "fen", "ply")
        if name == "browser" and len(f.join(shared, on=["site", "fen", "ply"], how="semi")) != len(
            f
        ):
            raise ValueError("Browser subset is misaligned")
    write_json(ROOT / "combined.json", out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "steps", nargs="+", choices=["train", "check", "test", "browser", "fit", "evaluate"]
    )
    args = p.parse_args()
    for name in args.steps:
        if name == "evaluate":
            run()
        elif name == "fit":
            train()
        else:
            build(records(name)).write_parquet(FOLDER / f"{name}.parquet")
        print(name, flush=True)
