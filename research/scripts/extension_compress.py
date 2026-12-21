"""Check WASM outputs for smaller exports on both retained and later positions."""

import argparse
import hashlib
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from candidate_replay import CACHE, CHECKS, WINDOWS
from candidate_replay import ROOT as PREVIOUS
from candidate_score import compare
from compact_reports import write_report
from extension_arena import ROOT
from extension_later import check_reference, load, predict
from extension_pack import VARIANTS as NAMES
from next_policy import by_game
from next_policy_data import digest
from next_warning import designs
from scipy.special import expit
from search_depth11 import sha

from swindlefish.winprob.mistake import value


def sample(month):
    if month == "november":
        check_reference()
        rows = []
        for i in range(WINDOWS):
            path = PREVIOUS / f"{i}.jsonl"
            if json.loads(path.with_suffix(".json").read_text())["policy"] != digest(path):
                raise ValueError("Changed November decisions")
            rows.extend(json.loads(line) for line in path.read_text().splitlines())
        return rows, json.loads(CACHE.read_text())
    rows, _, _, _ = load()
    return rows, predict(rows)


def infer(name, month, xs):
    path = ROOT / f"{month}-{name}.json"
    inputs = json.dumps(xs, allow_nan=False)

    stamp = dict(
        model=digest(ROOT / (name + ".onnx")),
        policy=digest(Path("app/candidate/policy.mjs")),
        runner=digest(Path("app/extension/policies.mjs")),
        inputs=hashlib.sha256(inputs.encode()).hexdigest(),
    )
    if path.exists():
        item = json.loads(path.read_text())
        if item["inputs"] != stamp:
            raise ValueError("Different compressed policy source")
        if item["checksum"] != sha(item["p"]):
            raise ValueError("Corrupted compressed predictions")
        return item["p"]
    output = subprocess.run(
        ["node", "extension/policies.mjs", name],
        cwd="app",
        input=inputs,
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    p = json.loads(output.stdout)
    if len(p) != len(xs):
        raise ValueError("Missing policy")
    path.write_text(json.dumps(dict(inputs=stamp, p=p, checksum=sha(p)), allow_nan=False))
    print(path, flush=True)
    return p


def probabilities(rows, full, compressed):
    groups = np.unique([r["game"] for r in rows], return_inverse=True)[1]
    w = full["warning"]
    old, new, trial, costs, labels, played = [], [], [], [], [], []
    width = max(len(r["x"]["moves"]) for r in rows)
    for row, pair, q in zip(rows, full["predictions"], compressed[: len(rows)], strict=True):
        moves = row["x"]["moves"]
        if len(q) != len(moves):
            raise ValueError("Different legal moves")
        pad = [0.0] * (width - len(q))
        old.append(pair[1]["p"] + pad)
        new.append(q + pad)
        trial.append(pair[0]["risk"])
        best = value(max(cp for u, cp, _ in row["sf"]))
        loss = {u: best - value(cp) for u, cp, _ in row["sf"]}
        costs.append([loss.get(u, -1) for u in moves] + [-1] * len(pad))
        before, after = row["judge"]
        labels.append(value(before) - value(after) > 0.05)
        played.append(moves.index(row["played"]))
    a, b = np.array(old), np.array(new)
    if not (np.isfinite(b).all() and b.min() >= 0 and np.allclose(b.sum(1), 1)):
        raise ValueError("Invalid policy")
    x = designs(trial, np.array(costs), {"original": a, "packed": b})
    ra, rb = expit(x["original"] @ w), expit(x["packed"] @ w)
    np.testing.assert_allclose(ra, [item[1]["risk"] for item in full["predictions"]], atol=1e-10)
    return groups, a, b, ra, rb, np.array(labels), np.array(played)


def report(rows, full, name, compressed):
    groups, a, b, ra, rb, labels, played = probabilities(rows, full, compressed)
    top1, top2 = a.argmax(1), b.argmax(1)
    at = np.arange(len(rows)), played
    tv = np.abs(a - b).sum(1) / 2
    special = []
    for x, q, p in zip(CHECKS, compressed[len(rows) :], full["checks"], strict=True):
        special.append(int(np.argmax(q) == np.argmax([p[u] for u in x["moves"]])))
    return dict(
        bytes=(ROOT / (name + ".onnx")).stat().st_size,
        different=int((top1 != top2).sum()),
        special_first=sum(special),
        mean_tv=by_game(groups, tv).mean(),
        p95_tv=np.quantile(tv, 0.95),
        max_tv=tv.max(),
        mean_warning_change=by_game(groups, abs(ra - rb)).mean(),
        first=compare(groups, top1 == played, top2 == played),
        nll=compare(groups, -np.log(np.maximum(a[at], 1e-8)), -np.log(np.maximum(b[at], 1e-8))),
        brier=compare(groups, (ra - labels) ** 2, (rb - labels) ** 2),
    )


def cases(rows):
    return [{k: r["x"][k] for k in ("history", "stm", "opp", "moves")} for r in rows] + CHECKS


def run(month):
    rows, full = sample(month)
    xs = cases(rows)

    def one(name):
        return report(rows, full, name, infer(name, month, xs))

    with ThreadPoolExecutor(max_workers=2) as pool:
        models = dict(zip(NAMES, pool.map(one, NAMES), strict=True))
    write_report(
        Path(f"docs/extension-{month}-compression.json"),
        dict(
            turns=len(rows), original_bytes=(PREVIOUS / "maia3.onnx").stat().st_size, models=models
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("month", choices=["november", "december"])
    run(parser.parse_args().month)
