"""Compare forecasts on the same Chess.com decisions and audit pregame information."""

import json
from collections import Counter
from pathlib import Path

import numpy as np
import polars as pl
from chesscom_check import with_pregame
from fit_v61 import OUT
from next_chesscom_search import ROOT, SOURCE, manifest, parts, roster, verify
from next_profiles import RATING, STYLE, load, targets
from next_score import MODEL, game_weights, paired, player_interval, save, separate
from scipy.special import expit
from validate_v5 import deployed_model, tree4
from validate_v6 import align

from swindlefish.winprob.trees import predict_logit
from swindlefish.winprob.v5 import base_logits, design, enrich
from swindlefish.winprob.v6 import calibrate_score, regularized
from swindlefish.winprob.v6 import forecasts as v6
from swindlefish.winprob.v61 import bounded, correction, fit_correction, logits

KEY = ["site", "ply_index"]
MODEL6 = json.loads(OUT.with_name("modelV6.json").read_text())


def read_search():
    games = roster()
    if json.loads((ROOT / "manifest.json").read_text()) != manifest(games):
        raise ValueError("Wrong search or roster")
    frames = []
    for path, batch in parts(games):
        verify(path, batch)
        frames.append(pl.read_parquet(path))
    f = pl.concat(frames, how="vertical_relaxed")
    train, test = (f.filter(pl.col("half") == k) for k in ("fit", "test"))
    separate(train, test)
    old_fit = pl.read_parquet("data/v5/chess-fit.parquet", columns=["site"])
    if set(old_fit["site"]) != set(train["site"]) or (len(train), len(test)) != (34359, 34611):
        raise ValueError("Unexpected calibration games or held-out turns")
    return train, test, targets(games)


def as_of(ratings, profiles):
    out = {}
    for site, pair in profiles.items():
        w, b = (entry["prior"] for entry in pair)
        if not w or not b:
            raise ValueError("Missing pregame rating")
        out[site] = dict(ratings[site], white=w, black=b)
    return out


def rated(f, ratings, mode="exact"):
    report = json.loads(Path("data/v34_report.json").read_text())
    result = with_pregame(f.with_row_index("_order"), ratings, mode, report)
    result = result.sort("_order").drop("_order")
    if not result.select(KEY).equals(f.select(KEY)):
        raise ValueError("Rating join lost or moved turns")
    return align(enrich(result))


def score(f):
    return bounded(f, logits(MODEL, f, "chesscom"))


def old_rows(test):
    saved = pl.read_parquet(sorted(SOURCE.glob("rows*/*.parquet")))
    old = test.select(*KEY, "can_win", "can_lose").join(
        saved, on=KEY, how="left", validate="1:1", maintain_order="left"
    )
    for k in ["result", "ply", "stm_clock", "opp_clock", "base_seconds", "increment"]:
        np.testing.assert_allclose(old[k].to_numpy(), test[k].to_numpy(), rtol=1e-6)
    return old


def raw_v4(f):
    model = deployed_model()
    return expit(predict_logit(model, f.select(model["features"]).to_numpy().astype(float)))


def historical(test, ratings, exact):
    old = old_rows(test)
    before = rated(old, ratings)
    after = rated(old, ratings, "post")
    f = rated(test, ratings)
    clean = rated(old, exact)
    if not f.select("stm_rating", "opp_rating").equals(test.select("stm_rating", "opp_rating")):
        raise ValueError("Reconstruction differs from historical ratings")
    mismatch = before["eval_scalar"].to_numpy() != f["eval_scalar"].to_numpy()
    return dict(
        different_evals=int(mismatch.sum()),
        different_mate_labels=int((before["is_mate"] != f["is_mate"]).sum()),
        v4_archived_post_to_prior=paired(f, raw_v4(after), raw_v4(before)),
        v4_archived_to_fresh=paired(f, tree4(before), tree4(f)),
        v4_as_of_to_fresh=paired(f, tree4(clean), tree4(rated(test, exact))),
        v61_prior_to_as_of=paired(f, score(f), score(rated(test, exact))),
    )


def forecasts(f):
    return dict(
        v2=expit(f["v2_logit"].to_numpy()),
        v34=expit(f["v34_logit"].to_numpy()),
        v4=tree4(f),
        v6=v6(MODEL6, f, "chesscom")[0],
        lichess_weights=bounded(f, logits(MODEL, f)),
        v61=score(f),
    )


def paired_players(f, p, q, players):
    return paired(f, p, q) | dict(player_ci=player_interval(f, p, q, players))


def vector(entry):
    return np.array([*entry["archive"], *entry["style"]])


def earlier_donors(f, players, starts):
    """Draw a control from an earlier game by unrelated players, with replacement."""
    rng = np.random.default_rng(7361)
    groups = {}
    donors = {}
    for site, tc, level in (
        f.unique("site").select("site", "time_class", "level").sort("site").iter_rows()
    ):
        groups.setdefault((tc, int(level // 200)), []).append(site)
    for games in groups.values():
        previous = []
        for site in sorted(games, key=starts.get):
            options = [
                s
                for s in previous
                if starts[s] < starts[site] and set(players[site]).isdisjoint(players[s])
            ]
            if options:
                donors[site] = options[rng.integers(len(options))]
            previous.append(site)
    return donors


def profiles_for(f, profiles, *, donors=None):
    games, first, index = np.unique(f["site"].to_numpy(), return_index=True, return_inverse=True)
    delta = np.zeros((len(games), len(RATING) + len(STYLE)))
    for i, site in enumerate(games):
        source = site if donors is None else donors.get(site)
        if source is not None:
            a, b = profiles[source]
            delta[i] = vector(a) - vector(b)
    sign = 1 - 2 * (f["ply_index"].to_numpy() % 2)
    return sign[:, None] * delta[index]


def designs(f, profiles, *, donors=None):
    z = logits(MODEL, f, "chesscom")
    scale = np.c_[z, np.ones(len(f))]
    x = profiles_for(f, profiles, donors=donors)
    return dict(
        scale=scale,
        rating=np.c_[scale, x[:, : len(RATING)]],
        style=np.c_[scale, x[:, len(RATING) :]],
        both=np.c_[scale, x],
    )


def coverage(f, profiles):
    counts = np.array([[v["n"] for v in profiles[k]] for k in set(f["site"])])
    return dict(
        games=len(counts),
        either=int(sum(counts.max(axis=1) > 0)),
        both=int(sum(counts.min(axis=1) > 0)),
        five=int(sum(counts.max(axis=1) >= 5)),
    )


def personalize(train, test, profiles, players, starts):
    w = game_weights(train)
    weights = {}
    for k, x in designs(train, profiles).items():
        n = x.shape[1] - 1
        weights[k] = regularized(
            x,
            train["result"].to_numpy(),
            [1] + [0] * n,
            [(0.5, 2)] + [(-1, 1)] * n,
            penalty=35,
            weights=w / w.mean(),
        )
    pred = {k: bounded(test, x @ weights[k]) for k, x in designs(test, profiles).items()}
    donors = earlier_donors(test, players, starts)
    shuffled = designs(test, profiles, donors=donors)["both"]
    pred["shuffle"] = bounded(test, shuffled @ weights["both"])
    more = np.array([max(v["n"] for v in profiles[k]) >= 5 for k in test["site"]])
    ref = pred["scale"]
    return dict(
        names=["v61", "intercept", *RATING, *STYLE],
        weights=weights,
        train=coverage(train, profiles),
        test=coverage(test, profiles),
        games_with_donor=len(donors),
        scale_vs_original=paired_players(test, score(test), ref, players),
        vs_scale={
            k: paired_players(test, ref, v, players) for k, v in pred.items() if k != "scale"
        },
        both_vs_shuffle=paired_players(test, pred["shuffle"], pred["both"], players),
        five_or_more=paired_players(test.filter(more), ref[more], pred["both"][more], players),
    )


def refit(train, test, players, original):
    def inputs(f):
        base = base_logits(MODEL["score"], f)
        return base, design(f, base)

    z, fit = inputs(train)
    _, evaluate = inputs(test)
    weights = calibrate_score(train, z)
    clock = fit_correction(train, fit @ weights)
    start = evaluate @ weights
    predictions = {
        "lichess_without_correction": bounded(test, evaluate @ MODEL["lichess"]["score"]),
        "lichess": original["lichess_weights"],
        "fresh": bounded(test, start),
        "fresh_with_correction": bounded(test, correction(test, start) @ clock),
    }
    return dict(
        weights=weights,
        correction=clock,
        vs_original={
            k: paired_players(test, original["v61"], p, players) for k, p in predictions.items()
        },
        vs_lichess={
            k: paired_players(test, predictions["lichess"], p, players)
            for k, p in predictions.items()
            if k != "lichess"
        },
    )


def run():
    train, test, info = read_search()
    profiles = load()
    ratings = json.loads((SOURCE / "pregame.json").read_text())
    exact = as_of(ratings, profiles)
    players = {site: item["players"] for site, item in info.items()}
    starts = {site: item["start"] for site, item in info.items()}
    fit = rated(train, exact)
    ref = rated(test, exact)
    p = forecasts(ref)
    app = rated(test, exact, "app")
    leak = rated(test, exact, "post")
    sites = set(ref["site"])
    counts = Counter(name for site in sites for name in players[site])
    out = dict(
        games=len(sites),
        rows=len(ref),
        players=len(counts),
        max_games=max(counts.values()),
        changed_ratings=sum(not v["matches"] for pair in profiles.values() for v in pair),
        historical=historical(test, ratings, exact),
        vs_v4={k: paired_players(ref, p["v4"], q, players) for k, q in p.items() if k != "v4"},
        vs_v6=paired_players(ref, p["v6"], p["v61"], players),
        app_vs_exact=paired_players(ref, p["v61"], score(app), players),
        post_vs_exact=paired_players(ref, p["v61"], score(leak), players),
        app_v61_vs_v4=paired_players(app, tree4(app), score(app), players),
        time_classes={},
        profiles=personalize(fit, ref, profiles, players, starts),
        calibration=refit(fit, ref, players, p),
    )
    for name in sorted(set(ref["time_class"])):
        mask = (ref["time_class"] == name).to_numpy()
        out["time_classes"][name] = paired_players(
            ref.filter(mask), p["v4"][mask], p["v61"][mask], players
        )
    save("chesscom", out)


if __name__ == "__main__":
    run()
