"""Audit every search and summarize matched games. Only aggregates leave data/."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import polars as pl
from fit_v3_gates import disagreement_check, reference_predictions
from label_replay_v62 import read
from replay_depth11 import EVALUATORS, IDENTITY, VERIFY_GAMES
from replay_v62 import build_id, public
from score_replay_v62 import checked_rows, clustered, duration, exports, influence, summarize_frame
from search_depth11 import MODES, PREVIOUS, ROOT, digest, roster, sha
from validate_v5 import compare, losses

from swindlefish.winprob.mistake import value

REPORT = Path("docs/depth11-results.json")


def verify_inputs(jobs, manifest):
    if (
        read(ROOT / "manifest.json") != manifest
        or exports() != read(Path("docs/v62-replay.json"))["assets"]
    ):
        raise ValueError("Changed searches or model assets")
    parity = read(ROOT / "parity.json")
    check = read(Path("docs/v62-latency.json"))
    if (
        parity["moves"] != check["exact_move_scores"]
        or parity["searches"] != check["matched_searches"]
        or parity["digest"] != digest(PREVIOUS / "isolated" / "search.jsonl")
    ):
        raise ValueError("Different browser reference")
    builds = {}
    for mode, evaluator in EVALUATORS.items():
        folder = ROOT / (mode + "-replay")
        info = read(folder / "manifest.json")
        builds[mode] = build_id(ROOT / ("build-" + evaluator + "-maia"))
        if (
            info["source"] != sha(manifest)
            or info["build"] != builds[mode]
            or info["policy"] != "maia"
            or info["verify_count"] != VERIFY_GAMES
            or info["mode"] != evaluator
            or info["sample"] != hashlib.sha256(json.dumps(jobs).encode()).hexdigest()
        ):
            raise ValueError("Different browser settings")
    return dict(builds=builds, reference=parity)


def decision(row, action, truth):
    if action["ply"] != truth["i"] or action["played"] != truth["played"]:
        raise ValueError("Wrong decision")
    moves = row.get("moves", [])
    uci = [m["uci"] for m in moves]
    prob = [m["probability"] for m in moves]
    if (
        len(uci) != len(action["moves"])
        or set(uci) != {m for m, _ in action["moves"]}
        or prob != sorted(prob, reverse=True)
        or not all(0 <= p <= 1 for p in [*prob, row["risk"]])
        or not math.isclose(sum(prob), 1, abs_tol=1e-7)
    ):
        raise ValueError("Invalid or missing Maia policy")
    played = truth["played"]
    before, after = truth["score"]
    return dict(
        site=action["site"],
        ply=truth["i"],
        mistake=value(before) - value(after) > 0.05,
        risk=row["risk"],
        first=uci[0],
        hit=played == uci[0],
        three=played in uci[:3],
        covered=played in uci,
        prob=prob[uci.index(played)] if played in uci else 0.0,
    )


def check_worker(job, record, verify):
    if not verify:
        if "verified" in record:
            raise ValueError("Unexpected worker subset")
        return 0
    indices = [
        list(range(int(job["white"]), job["plies"], 2)),
        list(range(int(not job["white"]), job["plies"], 2)),
    ]
    expected = [len(record["candidates"][side[len(side) // 2]]) for side in indices]
    if record.get("verified") != expected:
        raise ValueError("Missing live worker check")
    return sum(expected)


def collect(jobs, manifest):
    turns = {m: [] for m in MODES}
    decisions = {m: [] for m in MODES}
    times = {m: [] for m in MODES}
    exact = 0
    for index, job in enumerate(jobs):
        name = job["id"] + ".json"
        raw = read(ROOT / "games" / name)
        if raw["game"] != public(job) or raw["study"] != sha(manifest):
            raise ValueError("Changed game or study")
        for mode in MODES:
            result = read(ROOT / (mode + "-replay") / name)
            searches = raw["modes"][mode]
            if (
                result["engine"] != IDENTITY[mode]
                or [s["moves"] for s in searches] != result["candidates"]
            ):
                raise ValueError("Browser candidates changed")
            exact += check_worker(job, result, index < VERIFY_GAMES)
            played, actions = checked_rows(job, result)
            for item, row in zip(played, result["rows"][1:], strict=True):
                if not all(0 <= row[k] <= 1 for k in ("played", "v6", "cost", "live", "flag")):
                    raise ValueError("Invalid score")
                top = result["candidates"][row["ply"] - 1][0][0]
                turns[mode].append(
                    item
                    | dict(
                        cp=row["cp"],
                        top=top,
                        grade=row["label"],
                        cost=row["cost"],
                        narrow=row["narrow"],
                    )
                )
            for action, truth in zip(actions, raw["targets"], strict=True):
                row = result["rows"][action["ply"]]
                decisions[mode].append(decision(row, action, truth))
            if sum(bool(r.get("moves")) for r in result["rows"]) != len(actions):
                raise ValueError("Wrong prediction coverage")
            times[mode].append(sum(s["ms"] for s in searches))
    frames = {m: pl.DataFrame(t, infer_schema_length=None) for m, t in turns.items()}
    human = {m: pl.DataFrame(d, infer_schema_length=None) for m, d in decisions.items()}
    for group, keys in [
        (frames, ["site", "ply", "n", "y", "own", "stm"]),
        (human, ["site", "ply", "mistake"]),
    ]:
        for frame in group.values():
            if not group["classical"].select(keys).equals(frame.select(keys)):
                raise ValueError("Unpaired turns")
    return frames, human, times, exact


def contrast(a, b, old="v6", new="v6"):
    y = a["y"].to_numpy()
    p, q = a[old].to_numpy(), b[new].to_numpy()
    w = 1 / a["n"].to_numpy()
    shifts = np.abs(q - p)
    out = dict(
        per_game=compare(a, y, p, q, w),
        per_turn=compare(a, y, p, q),
        influence=influence(a["site"].to_numpy(), losses(y, q) - losses(y, p)),
        mean_abs=shifts.mean(),
        over_5pp=int((shifts > 0.05).sum()),
    )
    for k, mask in [("own", a["own"]), ("opponent", ~a["own"])]:
        m = mask.to_numpy()
        if m.any():
            out[k] = compare(a.filter(m), y[m], p[m], q[m])
    return out


def grade_changes(a, b):
    # The trial uses v6.1 grades in each setting, even where we score v6 forecasts.
    mask = a["own"]
    x, y = a.filter(mask), b.filter(mask)
    costs = (x["cost"] - y["cost"]).abs()
    old = x["narrow"]
    new = y["narrow"]
    return dict(
        reviewed=len(x),
        grade_changed=int((x["grade"] != y["grade"]).sum()),
        best_good_swaps=int(
            (
                ((x["grade"] == "best") & (y["grade"] == "good"))
                | ((x["grade"] == "good") & (y["grade"] == "best"))
            ).sum()
        ),
        top_changed=int((x["top"] != y["top"]).sum()),
        mean_cost_shift=costs.mean(),
        cost_over_5pp=int((costs > 0.05).sum()),
        mistake_boundary_changed=int(((x["cost"] > 0.1) != (y["cost"] > 0.1)).sum()),
        narrow_old=old.sum(),
        narrow_new=new.sum(),
        lost=(old & ~new).sum(),
        gained=(~old & new).sum(),
    )


def policy_results(human):
    ref = human["nnue"]
    site = ref["site"].to_numpy()
    y = ref["mistake"].to_numpy().astype(float)
    common = np.logical_and.reduce([f["covered"].to_numpy() for f in human.values()])
    out = dict(
        n=len(y), games=ref["site"].n_unique(), mistakes=int(y.sum()), common=int(common.sum())
    )
    metrics = {}
    for mode, f in human.items():
        risk = f["risk"].to_numpy()
        metrics[mode] = dict(
            top1=f["hit"].to_numpy().astype(float),
            top3=f["three"].to_numpy().astype(float),
            coverage=f["covered"].to_numpy().astype(float),
            risk_loss=losses(y, risk),
            risk_brier=(y - risk) ** 2,
            common_nll=-np.log(np.maximum(1e-8, f["prob"].to_numpy()[common])),
        )
        out[mode] = {k: float(v.mean()) for k, v in metrics[mode].items()} | dict(
            risk_mean=risk.mean()
        )
    for old in ["nnue", "classical"]:
        out[old + "_to_fast"] = {
            k: clustered(site[common] if k == "common_nll" else site, metrics["fast"][k] - arr)
            for k, arr in metrics[old].items()
        } | dict(first_changed=int((human[old]["first"] != human["fast"]["first"]).sum()))
    return out


def classical_followup(frame):
    """Explore the chosen grading setting on the same games after the depth comparison."""
    summary = summarize_frame(frame)
    summary["disagreement"] = {
        name: disagreement_check(
            frame["site"].to_numpy(), frame["y"].to_numpy(), frame["played"].to_numpy(), ref
        )
        for name, ref in reference_predictions(frame["cp"].to_numpy()).items()
    }
    return summary


def summarize(frames, human, times):
    a, b, c = frames["nnue"], frames["fast"], frames["classical"]
    windows = []
    for i in sorted(a["window"].unique()):
        mask = a["window"] == i
        windows.append(contrast(a.filter(mask), b.filter(mask))["per_game"]["delta"])
    checks = dict(
        nnue12_to_11_v61=contrast(a, b, "played", "played"),
        classical_v61_to_nnue11_v6=contrast(c, b, "played", "v6"),
        classical_v61_to_nnue12_v6=contrast(c, a, "played", "v6"),
        classical_to_nnue11_v61=contrast(c, b, "played", "played"),
        classical_to_nnue11_v6=contrast(c, b),
    )
    timing = {mode: duration(values) for mode, values in times.items()}
    ratio = np.asarray(times["fast"]) / np.asarray(times["nnue"])
    return dict(
        turns=len(a),
        primary=contrast(a, b),
        classical_followup=classical_followup(c),
        window_deltas=windows,
        comparisons=checks,
        grades_v61=dict(
            nnue12_to_11=grade_changes(a, b), classical12_to_nnue11=grade_changes(c, b)
        ),
        policy=policy_results(human),
        native_serial_ms=timing,
        median_time_ratio=np.median(ratio),
        faster_games=int((ratio < 1).sum()),
    )


def main():
    jobs, manifest = roster()
    audit = verify_inputs(jobs, manifest)
    frames, human, times, exact = collect(jobs, manifest)
    out = summarize(frames, human, times)
    if out["turns"] + len(jobs) != manifest["plies"]:
        raise ValueError("Incomplete games")
    out.update(
        manifest=manifest,
        audit=audit
        | dict(new_browser_searches=VERIFY_GAMES * 2 * len(MODES), new_browser_moves=exact),
    )
    REPORT.write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    print(out["turns"], out["policy"]["n"], out["primary"]["per_game"])


if __name__ == "__main__":
    main()
