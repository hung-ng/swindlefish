"""Freeze all candidates, then evaluate on disjoint November windows."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import polars as pl
from app_inputs_v61 import checks
from combine_v61 import BUNDLE, CACHE, POLICY, SCALES
from failure_v61 import diagnose
from fit_v6 import load, turns
from fit_v61 import FILES, MODES, OUT, metric, sha, write_json
from rows_v61 import BASE, EXTRA, V6
from sample_v6 import CAL, TEST, TRAIN, WINDOWS
from sample_v61 import MONTH, PHASE, ROOT
from validate_v5 import compare, opening, tree4
from validate_v6 import align, outcome_loss

from swindlefish.winprob.fit import max_calibration_error, reliability
from swindlefish.winprob.v5 import base_logits, design, evaluate
from swindlefish.winprob.v5 import forecasts as v5
from swindlefish.winprob.v6 import forecasts as v6
from swindlefish.winprob.v6 import probability
from swindlefish.winprob.v61 import bounded, correction, forecasts

LOCK = Path("docs/v61-freeze.json")
HUMAN = Path("research/swindlefish/winprob/policy_v61.json")
KEYS = ["site", "ply_index", "fen", "result", "flagged", "weight"]
PANELS = {"broad": 4000, "classical": 1600, "deep-nnue": 800}


def read(p):
    return json.loads(p.read_text())


def fingerprints():
    selection = read(ROOT / "selection.json")["lock"]
    policy = read(ROOT / "policy" / "freeze.json")
    before = read(Path("docs/v6-freeze.json"))
    fixed = {
        **before["files"],
        **before["controls"],
        **selection["files"],
        str(HUMAN): policy["policy"],
        str(POLICY): policy["classical"],
        str(ROOT / "variants.json"): selection["calibrations"],
        **{str(ROOT / f"{key}-fit.json"): value for key, value in selection["candidates"].items()},
    }
    for path, digest in fixed.items():
        if sha(Path(path)) != digest:
            raise ValueError(f"Changed candidate {path}")
    combination = read(CACHE)
    if combination["score"] != sha(OUT) or combination["policy"] != sha(POLICY):
        raise ValueError("Stale combination")
    paths = [
        *FILES,
        OUT,
        OUT.with_name("modelMistakeNNUE.json"),
        HUMAN,
        BUNDLE,
        SCALES,
        POLICY,
        CACHE,
        ROOT / "selection.json",
        ROOT / "variants.json",
        Path("docs/v61-protocol.md"),
        *[ROOT / f"{key}-fit.json" for key in MODES],
    ]
    return dict(
        score=selection["selected"],
        policy=policy["selected"],
        train=TRAIN,
        calibration=CAL,
        selection=TEST,
        test=MONTH,
        phase=PHASE,
        files={str(p): sha(p) for p in paths},
    )


def check_lock(freeze=False):
    current = fingerprints()
    if freeze and not LOCK.exists():
        LOCK.write_text(json.dumps(current, indent=2) + "\n")
    if current != read(LOCK):
        raise ValueError("Model or protocol changed after selection")


def history():
    prior = pl.concat(
        [
            load(months, games=True, columns=["site", "white_id", "black_id"], folder=folder)
            for months, folder in [([*TRAIN, CAL], BASE), (TRAIN, EXTRA)]
        ]
    )
    players = set(prior["white_id"]) | set(prior["black_id"])
    legacy = load([*TRAIN, CAL], games=True, columns=["site"])["site"]
    if not prior["site"].head(len(legacy)).equals(legacy):
        raise ValueError("Classical training cohort changed")
    previous = {
        json.loads(line)["site"]
        for i in range(WINDOWS)
        for line in Path(f"data/v5/raw/{MONTH}-{i}.jsonl").read_text().splitlines()
    }
    for path in Path("data/v5").glob(f"*{MONTH}.parquet"):
        if "site" in pl.read_parquet_schema(path):
            previous.update(pl.read_parquet(path, columns=["site"])["site"])
    seen = set(prior["site"])
    if len(seen) != len(prior):
        raise ValueError("Training or calibration games repeated")
    seen.update(load([TEST], games=True, columns=["site"], folder=V6 / "d6-k10-n500")["site"])
    return seen | previous, players, len(previous)


def panel(name, seen, players):
    folder = ROOT / name
    g = load([MONTH], games=True, folder=folder)
    f = load([MONTH], folder=folder)
    ids = set(g["site"])
    if len(g) != PANELS[name] or len(ids) != len(g) or not ids.isdisjoint(seen):
        raise ValueError("Overlapping or incomplete game roster")
    if ids != set(f["site"]) or f.n_unique(["site", "ply_index"]) != len(f):
        raise ValueError("Missing or repeated positions")
    fresh = [
        a not in players and b not in players
        for a, b in g.select("white_id", "black_id").iter_rows()
    ]
    meta = g.select("site", pl.col("flagged").alias("timeout")).with_columns(
        pl.Series("both_new", fresh),
        pl.Series("window", np.repeat(np.arange(WINDOWS), len(g) // WINDOWS)),
    )
    return align(f.join(meta, on="site", validate="m:1", maintain_order="left")), turns(g)


def matched(large, small):
    take = large["site"].is_in(small["site"].unique().implode()).to_numpy()
    if not large.filter(take).select(KEYS).equals(small.select(KEYS)):
        raise ValueError("Mismatched engine panels")
    return take


def candidates(f, p6, selected):
    params = read(ROOT / "variants.json")
    scores = {}
    for mode in (*MODES, "v6"):
        model = (read(FILES[2]) if mode == "v6" else read(ROOT / f"{mode}-fit.json")["model"])[
            "score"
        ]
        x = design(f, base_logits(model, f))
        for name, c in params.items():
            if name.startswith(mode + "."):
                scores[name] = bounded(f, correction(f, x @ c["score"]) @ c["correction"])
    picked = read(LOCK)["score"]
    np.testing.assert_allclose(scores[picked], selected, rtol=0, atol=1e-12)
    y = f["result"].to_numpy()
    pairs = [
        ("v6", "same.standard"),
        ("v6", "v6.matched"),
        ("v6.matched", "same.standard"),
        ("short.standard", "wide.standard"),
        ("same.standard", "wide.standard"),
    ]
    for mode in MODES:
        pairs.extend([(mode + ".standard", mode + ".clock"), (mode + ".clock", mode + ".depth")])
    all_scores = {"v6": p6, **scores}
    return dict(
        metrics={k: metric(f, q) for k, q in scores.items()},
        paired={a + "_to_" + b: compare(f, y, all_scores[a], all_scores[b]) for a, b in pairs},
    )


def details(f, decisions, models):
    y = f["result"].to_numpy()
    w = f["weight"].to_numpy()
    played = ~f["flagged"].to_numpy()
    part = f.filter(played)
    outcomes = {
        k: fn(models[k], f, "lichess") for k, fn in [("v5", v5), ("v6", v6), ("v61", forecasts)]
    }
    series = {"v4": tree4(f), **{k: result[0] for k, result in outcomes.items()}}
    p = series["v61"]
    out = {
        "against": {
            k: compare(part, y[played], q[played], p[played])
            for k, q in series.items()
            if k != "v61"
        }
    }
    out["calibration"] = {}
    for name, q in series.items():
        bins = reliability(y[played], q[played])
        out["calibration"][name] = dict(
            worst_pp=max_calibration_error(bins),
            brier=np.mean((q[played] - y[played]) ** 2),
            bins=bins,
        )
    out["per_turn"] = compare(part, y[played], series["v6"][played], p[played], w[played])
    out["live"] = compare(f, y, outcomes["v6"][3], outcomes["v61"][3], w)
    out["flag_effect"] = compare(f, y, p, outcomes["v61"][3], w)
    out["opening"] = opening(f, models["v61"]["opening"])
    out["draw"] = {"observed": (y[played] == 0.5).mean()}
    truth = decisions["flagged"].to_numpy()
    fast = decisions["stm_clock"].to_numpy() < 3
    out["flag"] = {}
    for name, (q, d, r, live) in outcomes.items():
        live_d = d * (1 - r) + r * (~f["can_lose"].to_numpy())
        out["draw"][name] = dict(
            predicted=d[played].mean(),
            loss=outcome_loss(y, q, d)[played].mean(),
            live_loss=np.average(outcome_loss(y, live, live_d), weights=w),
        )
        if name == "v5":
            continue
        model = models[name]
        risk = probability(evaluate(model["flag"], decisions), model["lichess"]["flag"])
        for cut, m in [("all", np.ones(len(truth), bool)), ("under3", fast)]:
            out["flag"].setdefault(cut, dict(turns=int(m.sum()), observed=truth[m].mean()))[
                name
            ] = dict(predicted=risk[m].mean(), brier=((risk[m] - truth[m]) ** 2).mean())
    out["failures"] = diagnose(f, series["v4"], p)
    out["variants"] = candidates(part, series["v6"][played], p[played])
    out["v6_slices"] = {}
    gap = abs(f["gap"].to_numpy())
    tags = f["tagged"].to_numpy()
    slices = {
        "tagged": tags,
        "untagged": ~tags,
        "gap250": gap > 250,
        "close": gap <= 100,
        "both_new": f["both_new"].to_numpy(),
        "low_time": f["stm_clock"].to_numpy() <= 10,
        **{f"window{i}": f["window"].to_numpy() == i for i in range(WINDOWS)},
    }
    for name, mask in slices.items():
        m = played & mask
        if m.any():
            out["v6_slices"][name] = compare(f.filter(m), y[m], series["v6"][m], p[m])
    return out, series


def cross(large, small):
    a, pa = large
    b, pb = small
    mask = matched(a, b)
    keep = ~b["flagged"].to_numpy()
    frame = b.filter(keep)
    y = frame["result"].to_numpy()
    before = {k: q[mask][keep] for k, q in pa.items()}
    after = {k: q[keep] for k, q in pb.items()}
    return {k: compare(frame, y, before[k], after[k]) for k in before} | {
        k + "_second_vs_v61_first": compare(frame, y, after[k], before["v61"])
        for k in ("v4", "v5", "v6")
    }


def transfer(models):
    # The existing cross-site test was reported for v6. It is a regression check.
    f = align(pl.read_parquet("data/v5/d12-single-h16-n100-fresh.parquet"))
    seen = set(pl.read_parquet("data/v5/chess-fit.parquet", columns=["site"])["site"])
    if not seen.isdisjoint(f["site"]):
        raise ValueError("Chess.com calibration overlap")
    y = f["result"].to_numpy()
    p6, _, _, live6 = v6(models["v6"], f, "chesscom")
    p, draw, _, live = forecasts(models["v61"], f, "chesscom")
    m = ~f["flagged"].to_numpy()
    return dict(
        played=compare(f.filter(m), y[m], p6[m], p[m]),
        live=compare(f, y, live6, live, f["weight"].to_numpy()),
        draw_predicted=draw[m].mean(),
        draw_observed=(y[m] == 0.5).mean(),
    )


def main():
    check_lock()
    seen, players, n = history()
    out = {"selection": read(ROOT / "selection.json"), "old_november_games": n}
    models = {
        name: read(path)
        for name, path in zip(("v5", "v6", "v61"), [FILES[1], FILES[2], OUT], strict=True)
    }
    saved = {}
    for name in PANELS:
        f, decisions = panel(name, seen, players)
        out[name], series = details(f, decisions, models)
        saved[name] = (f, series)
        print(name, len(f), flush=True)
    out["shallow_to_deep"] = cross(saved["broad"], saved["classical"])
    out["classical_to_nnue"] = cross(saved["classical"], saved["deep-nnue"])
    out["chesscom_reused"] = transfer(models)
    out["app_inputs"] = checks(saved["broad"][0], saved["classical"][0], models)
    write_json(ROOT / "scores.json", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    if parser.parse_args().freeze:
        check_lock(True)
    else:
        main()
