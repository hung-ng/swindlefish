"""Audit pilot search costs and score paired errors on the engine points scale."""

from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import fmean, stdev

import next_adaptive_nnue as nnue
import numpy as np
from next_adaptive import NODES, PROBE, REFERENCE, ROOT, positions, roster, select
from search_depth11 import sha

from swindlefish.winprob.mistake import value

REPORT = Path("docs/next-adaptive-results.json")
ARMS = ("uniform", "adaptive", "random", "depth12", "probe")


def audit_budget(rows, balance):
    for j, row in enumerate(rows):
        if row["target"] != balance // (len(rows) - j):
            raise ValueError("Wrong remaining node balance")
        balance -= row["nodes"]


def audit(job, row, meta):
    states = positions(job)
    if (
        row["id"] != job["id"]
        or row["study"] != sha(meta)
        or row["plies"] != [b[0] for b in states]
        or row["boards"] != sha([b[1] for b in states])
    ):
        raise ValueError("Unmatched game, boards or settings")
    probes = row["probe"]
    budget = NODES * len(states)
    if any(p["target"] != PROBE for p in probes):
        raise ValueError("Wrong probe cost")
    if any(p["target"] != REFERENCE for p in row["reference"]):
        raise ValueError("Wrong reference")
    if any(p["target"] is not None or p["depth"] != 12 for p in row["depth12"]):
        raise ValueError("Wrong depth")
    audit_budget(row["uniform"], budget)
    for name in ("adaptive", "random"):
        indices = select(probes, job["id"], name == "adaptive")
        if list(row[name]) != list(map(str, indices)):
            raise ValueError("Search allocation changed")
        audit_budget(list(row[name].values()), budget - sum(p["nodes"] for p in probes))
    for name in (*ARMS, "reference"):
        for result, (_, _, legal) in zip(outputs(row, name), states, strict=True):
            if (
                result["move"] not in legal
                or result["nodes"] <= 0
                or len(result["cp"]) != 3
                or not math.isfinite(result["ms"])
                or result["ms"] <= 0
            ):
                raise ValueError("Invalid recorded search")


def outputs(row, name):
    if name in ("adaptive", "random", "warm", "cold"):
        return [row[name].get(str(i), p) for i, p in enumerate(row["probe"])]
    return row[name]


def bill(row, name):
    if name in ("adaptive", "random", "warm", "cold"):
        return row["probe"] + list(row[name].values())
    return row[name]


def cost(game_rows, name):
    paid = [bill(r, name) for r in game_rows]
    nodes = [sum(p["nodes"] for p in paid_game) for paid_game in paid]
    ms = [
        sum(p["ms"] for p in paid_game) + row.get(name + "_ms", 0)
        for row, paid_game in zip(game_rows, paid, strict=True)
    ]
    depth = [p["depth"] for r in game_rows for p in outputs(r, name)]
    return dict(
        searches=sum(map(len, paid)),
        nodes=sum(nodes),
        seconds=sum(ms) / 1000,
        game_ms_p50=float(np.median(ms)),
        game_ms_p95=float(np.quantile(ms, 0.95)),
        median_depth=float(np.median(depth)),
        shallower_than_reference=sum(
            p["depth"] < ref["depth"]
            for r in game_rows
            for p, ref in zip(outputs(r, name), r["reference"], strict=True)
        ),
    )


def points(search):
    return value(search["cp"][-1])


def drops(rows):
    """Switch the post-move evaluation back to the perspective of the mover."""
    return [points(a) - value(-b["cp"][-1]) for a, b in zip(rows[::2], rows[1::2], strict=True)]


def errors(rows, judge):
    pairs = list(zip(rows, judge, strict=True))
    changes = list(zip(drops(rows), drops(judge), strict=True))
    return dict(
        score_mae_pp=100 * fmean(abs(points(a) - points(b)) for a, b in pairs),
        top_move_disagreement_pct=100 * fmean(a["move"] != b["move"] for a, b in pairs),
        drop_mae_pp=100 * fmean(abs(a - b) for a, b in changes),
        call_disagreement_pct=100 * fmean((a > 0.05) != (b > 0.05) for a, b in changes),
    )


def paired(first, second):
    delta = [a - b for a, b in zip(first, second, strict=True)]
    center = fmean(delta)
    half = 1.96 * stdev(delta) / math.sqrt(len(delta))
    return dict(
        delta=center,
        ci95=[center - half, center + half],
        lower=sum(x < 0 for x in delta),
        higher=sum(x > 0 for x in delta),
    )


def compare(records, judge):
    scores = {name: [errors(outputs(r, name), r[judge]) for r in records] for name in ARMS}
    metrics = scores["uniform"][0].keys()
    means = {
        name: {metric: fmean(s[metric] for s in games) for metric in metrics}
        for name, games in scores.items()
    }
    comparisons = {}
    for control in ("uniform", "random", "depth12"):
        comparisons["adaptive_minus_" + control] = {
            m: paired([s[m] for s in scores["adaptive"]], [s[m] for s in scores[control]])
            for m in metrics
        }
    cases = sum(len(r[judge]) for r in records)
    calls = {}
    for name in ARMS:
        pairs = [
            (a > 0.05, b > 0.05)
            for r in records
            for a, b in zip(drops(outputs(r, name)), drops(r[judge]), strict=True)
        ]
        calls[name] = dict(
            extra=sum(a and not b for a, b in pairs), missed=sum(b and not a for a, b in pairs)
        )
    return dict(
        games=len(records),
        boards=cases,
        moves=cases // 2,
        judge_calls=sum(delta > 0.05 for r in records for delta in drops(r[judge])),
        call_counts=calls,
        game_means=means,
        paired=comparisons,
    )


def allocation(records):
    """Where did the second pass help, and what did it cost the other boards?"""
    groups = {"selected": [], "remaining": []}
    for r in records:
        for i, (p, uniform, ref) in enumerate(
            zip(r["probe"], r["uniform"], r["reference"], strict=True)
        ):
            extra = r["adaptive"].get(str(i))
            groups["selected" if extra else "remaining"].append(
                [100 * abs(points(a) - points(ref)) for a in (p, uniform, extra or p)]
            )
    summary = {}
    for name, rows in groups.items():
        p, u, a = map(fmean, zip(*rows, strict=True))
        summary[name] = dict(boards=len(rows), probe_mae_pp=p, uniform_mae_pp=u, adaptive_mae_pp=a)
    return summary


def within_budget(row):
    target = NODES * len(row["plies"])
    return all(
        abs(sum(p["nodes"] for p in bill(row, name)) - target) <= 0.001 * target
        for name in ("adaptive", "random", "uniform")
    )


def report(jobs, meta):
    if json.loads((ROOT / "manifest.json").read_text()) != meta:
        raise ValueError("Unmatched roster")
    stamp = nnue.settings(meta)
    sensitivity = {j["id"] for j in nnue.subset(jobs)}
    records = []
    for job in jobs:
        filename = job["id"] + ".json"
        row = json.loads((ROOT / filename).read_text())
        audit(job, row, meta)
        if job["id"] in sensitivity:
            other = json.loads((nnue.FOLDER / filename).read_text())
            if other["study"] != stamp or other["boards"] != row["boards"]:
                raise ValueError("Unmatched NNUE reference")
            for p, (_, _, legal) in zip(other["rows"], positions(job), strict=True):
                if p["move"] not in legal:
                    raise ValueError("Illegal NNUE result")
            row["nnue"] = other["rows"]
        if row["plies"]:
            records.append(row)
    costs = {name: cost(records, name) for name in (*ARMS, "reference")}
    target = NODES * sum(len(r["plies"]) for r in records)
    for name in ("adaptive", "random", "uniform"):
        if abs(costs[name]["nodes"] / target - 1) > 0.005:
            raise ValueError("Aggregate spending differs from target by over 0.5%")
    matched = [r for r in records if within_budget(r)]
    close = compare(matched, "reference")
    return dict(
        study=meta,
        target_nodes=target,
        costs=costs,
        classical=compare(records, "reference"),
        allocation_by_board=allocation(records),
        within_0_1_pct_per_game=dict(
            games=len(matched), adaptive_minus_uniform=close["paired"]["adaptive_minus_uniform"]
        ),
        nnue_settings=stamp,
        nnue=compare([r for r in records if "nnue" in r], "nnue"),
    )


if __name__ == "__main__":
    REPORT.write_text(json.dumps(report(*roster()), indent=2, allow_nan=False) + "\n")
