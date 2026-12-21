"""Test warnings against independent labels, including moves omitted from the list."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from browser_nnue_v61 import DIGEST, NET
from grading_replay import records, sources, validate
from grading_search import PLAN, november
from mistake_rows import label
from next_mistakes import NAMES, checked_sample, labels
from next_policy import by_game, interval
from next_policy_clock import matrix
from next_policy_data import NOV, digest, identity
from next_score import save
from rows_v6 import ENGINE, Search
from sample_v6 import key

from swindlefish.winprob.mistake import value

CACHE = Path("data/next/judge.json")


def pick(rows):
    groups = defaultdict(list)
    for i, r in enumerate(rows):
        groups[r["game"]].append(i)

    def rank(i):
        return key(f"judge:{rows[i]['game']}:{rows[i]['x']['ply']}")

    return sorted(i for group in groups.values() for i in sorted(group, key=rank)[:4])


def outcomes(rows, indices, source):
    network = ENGINE.parent / NET
    meta = dict(
        source=source,
        indices=indices,
        engine=digest(ENGINE),
        net=digest(network),
        depth=10,
        hash_mb=2,
        code=digest(Path("research/scripts/mistake_rows.py")),
    )
    if meta["net"] != DIGEST:
        raise ValueError("Different network")
    if CACHE.exists():
        record = json.loads(CACHE.read_text())
        if record["inputs"] != meta or len(record["targets"]) != len(indices):
            raise ValueError("Changed positions or judging conditions")
        return np.array(record["targets"])
    targets = []
    with Search(2) as sf:
        sf.send(
            f"setoption name Use NNUE value true\nsetoption name EvalFile value {network.resolve()}"
        )
        sf.ready()
        for i in indices:
            r = rows[i]
            before, after = label(sf, r["x"]["history"][-1], r["played"], meta["depth"])
            targets.append(value(before) - value(after) > 0.05)
            if len(targets) % 1000 == 0:
                print(len(targets), len(indices), flush=True)
    tmp = CACHE.with_suffix(".partial")
    tmp.write_text(json.dumps(dict(inputs=meta, targets=targets)))
    tmp.replace(CACHE)
    return np.asarray(targets)


def reference(rows, indices):
    games = november()
    validate(games, NOV, PLAN)
    reviews = NOV / "reviews"
    manifest = json.loads((reviews / "manifest.json").read_text())
    if manifest != dict(files=sources(), search=digest(NOV / "manifest.json")):
        raise ValueError("Stale trial")
    lookup = {identity(g["site"]): g for g in games}
    costs = np.full((len(indices), max(len(r["x"]["moves"]) for r in rows)), -1.0)
    baseline = np.zeros(len(indices))
    active = record = lines = None
    for j, i in enumerate(indices):
        r = rows[i]
        if active != r["game"]:
            active = r["game"]
            job = lookup[active]
            lines, stamp = records(job, NOV)
            record = json.loads((reviews / (job["id"] + ".json")).read_text())
            if record["source"] != stamp or record["id"] != job["id"]:
                raise ValueError("Changed search")
        loss, _ = labels(r, lines)
        costs[j, : len(loss)] = loss
        entry = record["rows"][r["x"]["ply"]]
        if entry["ply"] != r["x"]["ply"] + 1 or not 0 <= entry["risk"] <= 1:
            raise ValueError("No trial estimate for this turn")
        baseline[j] = entry["risk"]
    return costs, baseline


def run():
    rows, source = checked_sample()
    indices = pick(rows)
    y = outcomes(rows, indices, source)
    costs, trial = reference(rows, indices)
    games, groups = np.unique([rows[i]["game"] for i in indices], return_inverse=True)
    missing = np.array([rows[i]["played"] not in rows[i]["sf"] for i in indices])
    out = dict(
        games=len(games),
        turns=len(y),
        mistakes=int(sum(y)),
        unlisted=int(sum(missing)),
        unlisted_events=int(sum(missing & y)),
        rate=by_game(groups, y).mean(),
        models={},
        omitted={},
    )
    predictions = {"trial": trial}
    for k in NAMES:
        p = matrix(k, rows, "november", source)[indices]
        out["omitted"][k] = by_game(groups, (p * (costs < 0)).sum(axis=1)).mean()
        predictions[k] = (p * (costs > 0.05)).sum(axis=1)
        predictions[k + "_blend"] = (trial + predictions[k]) / 2
    base = by_game(groups, (trial - y) ** 2)
    for k, p in predictions.items():
        brier = by_game(groups, (p - y) ** 2)
        out["models"][k] = dict(
            rate=by_game(groups, p).mean(), brier=brier.mean(), vs_trial=interval(brier - base)
        )
    save("judge", out)


if __name__ == "__main__":
    run()
