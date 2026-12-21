"""Compare two refits with the fixed last-ten-second slopes on held-out November games."""

import json
from pathlib import Path

import numpy as np
import polars as pl
from candidate_sample import inputs as candidate_inputs
from clock_v62 import MODEL as SHORT
from compact_reports import write_report
from extension_sample import CANDIDATE, EARLIER, ROOT, WINDOWS, digest, roster, stamp
from next_fresh_sample import metadata as early_inputs
from next_score import MODEL, paired, player_interval, separate
from next_time import live

from swindlefish.winprob.clock_v62 import clock_risk
from swindlefish.winprob.v6 import regularized
from swindlefish.winprob.v61 import bounded, logits

BANDS = ("under1500", "1500to1899", "1900up")
PACES = ("under180", "180up")
GROUPS = tuple(r + "_" + t for r in BANDS for t in PACES)


def load(folder):
    shards = []
    for i in range(WINDOWS):
        table = folder / f"{i}.parquet"
        tag = json.loads(table.with_suffix(".json").read_text())
        if folder == ROOT:
            if stamp(i) != tag:
                raise ValueError("Different held-out data")
        elif folder == EARLIER:
            if tag != dict(early_inputs(i), rows=digest(table)):
                raise ValueError("Different earlier clock data")
        elif tag["inputs"] != candidate_inputs(i) or tag["table"] != digest(table):
            raise ValueError("Different candidate clock data")
        shards.append(pl.read_parquet(table))
    f = pl.concat(shards, how="vertical_relaxed")
    use = (pl.col("increment") == 0) & (pl.col("stm_clock") < 3)
    if folder == ROOT and f.filter(~use).height:
        raise ValueError("Wrong target turns")
    return f.filter(use)


def bands(f):
    rating = np.searchsorted([1500, 1900], f["stm_rating"].to_numpy(), side="right")
    pace = (f["base_seconds"].to_numpy() >= 180).astype(int)
    return rating * 2 + pace


def inputs(f):
    return np.c_[
        logits(MODEL, f),
        np.clip(1 - f["stm_clock"].to_numpy() / 10, 0, 1),
        np.clip(1 - f["opp_clock"].to_numpy() / 10, 0, 1),
    ]


def fit(x, y, g):
    if len(y) == 0 or not np.isfinite(x).all():
        raise ValueError("Missing training turns")
    fixed = json.loads(Path("docs/next-time.json").read_text())["score_weights"][3:5]
    bounds = [(1, 1), (-1, 0), (0, 1)]
    pooled = regularized(x, y, [1, *fixed], bounds, penalty=35)
    weights = {}
    for i, name in enumerate(GROUPS):
        use = g == i
        if not use.any():
            raise ValueError("Missing clock stratum")
        weights[name] = dict(
            turns=int(use.sum()),
            coefficients=regularized(x[use], y[use], pooled, bounds, penalty=70),
        )
    return dict(fixed=[1, *fixed], pooled=pooled, groups=weights)


def forecasts(f, params):
    x = inputs(f)
    cells = np.array([params["groups"][k]["coefficients"] for k in GROUPS])
    z = np.sum(x * cells[bands(f)], axis=1)
    return dict(
        original=bounded(f, x[:, 0]),
        fixed=bounded(f, x @ params["fixed"]),
        pooled=bounded(f, x @ params["pooled"]),
        stratified=bounded(f, z),
    )


def summary(f, estimates, mask):
    panel = f.filter(mask)

    def compare(base, name):
        result = paired(panel, estimates[base][mask], estimates[name][mask])
        return {k: result["turn"][k] for k in ("candidate", "delta", "ci", "bias")} | {
            "game_delta": result["delta"],
            "game_ci": result["ci"],
        }

    ref = paired(panel, estimates["original"][mask], estimates["fixed"][mask])["turn"]
    return dict(
        turns=len(panel),
        games=panel["site"].n_unique(),
        original=ref["reference"],
        bias=ref["reference_bias"],
        fixed=compare("original", "fixed"),
        pooled=compare("original", "pooled"),
        stratified=compare("original", "stratified"),
        pooled_vs_fixed=compare("fixed", "pooled"),
        vs_pooled=compare("pooled", "stratified"),
        vs_fixed=compare("fixed", "stratified"),
    )


def run():
    earlier, players, n = roster()
    a, b = load(EARLIER), load(CANDIDATE)
    train = pl.concat([a, b], how="vertical_relaxed").filter(~pl.col("flagged"))
    params = fit(inputs(train), train["result"].to_numpy(), bands(train))
    test = load(ROOT)
    separate(a, b, test)
    if not set(test["site"]).issubset(players):
        raise ValueError("Roster mismatch")
    estimates = forecasts(test, params)
    flag = clock_risk(MODEL, json.loads(SHORT.read_text()), test)
    board = {k: live(test, p, flag) for k, p in estimates.items()}
    g = bands(test)
    played = ~test["flagged"].to_numpy()
    new = np.array([earlier.isdisjoint(players[s]) for s in test["site"]])
    ci = {
        k: player_interval(
            test.filter(played),
            estimates["original"][played],
            estimates[k][played],
            players,
            equal_games=False,
        )
        for k in ["fixed", "pooled", "stratified"]
    }
    report = dict(
        earlier_ids=n,
        games=len(players),
        training=len(train),
        params=params,
        played=summary(test, estimates, played),
        player_ci=ci,
        live=summary(test, board, np.ones(len(test), dtype=bool)),
        new_players=summary(test, estimates, played & new),
        strata={k: summary(test, estimates, played & (g == i)) for i, k in enumerate(GROUPS)},
        ratings={k: summary(test, estimates, played & (g // 2 == i)) for i, k in enumerate(BANDS)},
        speeds={k: summary(test, estimates, played & (g % 2 == i)) for i, k in enumerate(PACES)},
    )
    write_report(Path("docs/extension-clocks.json"), report)
    print("Training turns, test turns", len(train), len(test))


if __name__ == "__main__":
    run()
