"""Does a player's earlier rating trajectory generalize to unseen players?"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import polars as pl
from chesscom_check import with_pregame
from fit_v5 import OUTPUT
from sample_v5 import ROOT
from scipy.special import logit
from validate_v5 import compare, tree4

from swindlefish.winprob.fit import fit, predict
from swindlefish.winprob.v5 import enrich, forecasts


def history(archives, urls):
    # Only strictly earlier games of the same time class. The archives are local.
    people = defaultdict(list)
    with archives.open() as f:
        for line in f:
            entry = json.loads(line)
            name = entry["key"].rsplit(" ", 1)[0]
            for url, end, tc, rating in entry["rows"]:
                if rating is not None:
                    people[name, tc].append((end, url, rating))
    found = defaultdict(list)
    for (name, _tc), events in people.items():
        events.sort()
        for i, (end, url, _) in enumerate(events):
            if url not in urls:
                continue
            prior = [rating for t, _, rating in events[:i] if t < end]
            if not prior:
                continue
            n = len(prior)
            trend = (prior[-1] - prior[-min(n, 20)]) * n / (n + 20)
            found[url].append((name, (prior[-1], np.log1p(n), trend / 100)))
    return found


def profile(f, root):
    ratings = json.loads((root / "pregame.json").read_text())
    # Link and API URL can differ on the Chess.com exports.
    mapping = {}
    for name in ["fresh"] if root == ROOT else ["strat_seed", "strat_opp"]:
        from collect_chesscom import _LINK_RE, _PLAYER_RE

        for line in (root / (name + ".jsonl")).open():
            item = json.loads(line)
            names = dict(_PLAYER_RE.findall(item["pgn"]))
            link = _LINK_RE.search(item["pgn"])[1]
            mapping[item["url"]] = (link, names["White"].lower(), names["Black"].lower())
    links = set(f["site"])
    hits = history(
        root / "pregame.archives.jsonl", {k for k, v in mapping.items() if v[0] in links}
    )
    vectors = {}
    for url, pair in hits.items():
        link, w, b = mapping[url]
        pair = dict(pair)
        if w not in pair or b not in pair:
            continue
        a, c = pair[w], pair[b]
        if a[0] != ratings[link]["white"] or c[0] != ratings[link]["black"]:
            continue
        vectors[link] = [a[1] - c[1], a[2] - c[2]]
    print("coverage", len(vectors), len(links))
    return np.array([vectors.get(site, [0.0, 0.0]) for site in f["site"]]) * (
        1 - 2 * (f["ply"].to_numpy()[:, None] % 2)
    )


def shuffle_profiles(f, x):
    """Swap whole games within rating bands, preserving both players' perspectives."""
    rng = np.random.default_rng(5)
    _, first, idx = np.unique(f["site"].to_numpy(), return_index=True, return_inverse=True)
    sign = 1 - 2 * (f["ply"].to_numpy()[:, None] % 2)
    bands = f["level"].to_numpy()[first] // 200
    source = first.copy()
    for band in np.unique(bands):
        rows = bands == band
        source[rows] = rng.permutation(first[rows])
    return (sign * x)[source[idx]] * sign


def main():
    bundle = json.loads(OUTPUT.read_text())
    fitrows = pl.read_parquet(ROOT / "chess-fit.parquet").filter(~pl.col("flagged"))
    test = pl.read_parquet(ROOT / "d12-single-h16-n100-fresh.parquet").filter(~pl.col("flagged"))
    y = fitrows["result"].to_numpy()
    target = test["result"].to_numpy()
    a = profile(fitrows, Path("data/chesscom"))
    b = profile(test, ROOT)

    def base(f):
        return logit(np.clip(forecasts(bundle, f, "chesscom")[0], 0.0001, 0.9999))

    z1, z2 = base(fitrows), base(test)
    ref = predict(z2[:, None], *fit(z1[:, None], y))
    out = {}
    for key, u, v in [("history", a, b), ("shuffle", a, shuffle_profiles(test, b))]:
        q = predict(np.c_[z2, v], *fit(np.c_[z1, u], y))
        out[key] = compare(test, target, ref, q)
    app = enrich(
        with_pregame(
            test,
            json.loads((ROOT / "pregame.json").read_text()),
            "app",
            json.loads(Path("data/v34_report.json").read_text()),
        )
    )
    out["app_ratings"] = compare(
        app, app["result"].to_numpy(), tree4(app), forecasts(bundle, app, "chesscom")[0]
    )
    (ROOT / "players.json").write_text(json.dumps(out, indent=2) + "\n")
    print(out)


if __name__ == "__main__":
    main()
