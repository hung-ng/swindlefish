"""Matched classical refit, scaling comparison and score calibration."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import polars as pl
from fit_v5 import classifier
from fit_v6 import calibration, flag_model, load, pregame, turns
from rows_v61 import BASE, EXTRA, block
from sample_v6 import CAL, COUNT, TEST, TRAIN, WINDOWS
from sample_v6 import ROOT as V6
from sample_v61 import ROOT
from validate_v5 import losses

from swindlefish.winprob.fit import max_calibration_error, reliability
from swindlefish.winprob.v5 import MONOTONE, base_logits, design
from swindlefish.winprob.v6 import BOARD, calibrate_score
from swindlefish.winprob.v61 import IDENTITY, bounded, correction, fit_correction

OUT = Path("app/src/model/modelV61.json")
MODES = ("same", "short", "wide")
FILES = [Path(f"app/src/model/modelV{i}.json") for i in (4, 5, 6)] + [
    Path("app/src/model/modelMistake.json")
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path, obj):
    temp = path.with_suffix(".partial")
    temp.write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False))
    temp.replace(path)


def played(f):
    return f.filter(~pl.col("flagged"))


def four(f, games):
    # Reconstruct exactly the first of v6's two circular blocks, including wraparound.
    selected = [
        (s, i)
        for s, n in games.select("site", pl.col("clock").list.len()).iter_rows()
        for i in block(s, n)
    ]
    keys = pl.DataFrame(selected, schema=["site", "ply_index"], orient="row")
    matched = f.join(keys, on=["site", "ply_index"], how="semi", maintain_order="left")
    if len(matched) != len(keys):
        raise ValueError("Incomplete first block")
    return matched


def batches(mode, months=TRAIN):
    columns = [*BOARD, "site", "ply_index", "flagged", "result"]
    for folder in [BASE, EXTRA] if mode == "wide" else [BASE]:
        for month in months:
            for i in range(WINDOWS):
                p = folder / f"{month}-{i}.parquet"
                g = pl.read_parquet(p.with_suffix(".games.parquet"))
                f = played(pl.read_parquet(p, columns=columns))
                if len(g) != COUNT or set(f["site"]) != set(g["site"]):
                    raise ValueError(p)
                if folder == BASE and mode != "same":
                    f = four(f, g)
                yield g, f.select(*BOARD, "result").cast(pl.Float32)


def fit(mode):
    tables = []
    games = []
    for g, f in batches(mode):
        games.append(g)
        tables.append(f)
    g = pl.concat(games, how="vertical_relaxed")
    f = pl.concat(tables)
    del games, tables
    ids = set(g["site"])
    if len(ids) != len(g) or not ids.isdisjoint(load([CAL], games=True, columns=["site"])["site"]):
        raise ValueError("Duplicate or overlapping samples")
    stats = dict(games=len(g), positions=len(f), tagged=g["tagged"].sum())
    print(mode, stats, flush=True)
    bundle = {}
    if mode != "short":
        bundle["opening"] = pregame(g)
        bundle["flag"], stats["clock"] = flag_model(g)
    del g, ids
    y = f["result"].to_numpy()
    if mode != "short":
        print("clock ready", flush=True)
        bundle["draw"] = classifier(f, BOARD, y == 0.5, 140, 31, {}, 240)
    print("fitting score", flush=True)
    bundle["score"] = classifier(f, BOARD, y, 300, 95, MONOTONE | {"gap": 1}, 360)
    write_json(ROOT / f"{mode}-fit.json", dict(model=bundle, stats=stats))
    print("fitted", mode, flush=True)


def settings(bundle, shallow, deep, clocks):
    c = calibration(bundle, shallow, clocks)
    bundle["lichess"] = c
    source = played(shallow)
    z = design(source, base_logits(bundle["score"], source)) @ c["score"]
    clock = fit_correction(source, z)
    target = played(deep)
    u = design(target, base_logits(bundle["score"], target)) @ c["score"]
    depth = fit_correction(target, u, clock, penalty=120)
    return {"standard": IDENTITY, "clock": clock, "depth": depth}


def metric(f, q):
    y = f["result"].to_numpy()
    return dict(
        rows=len(f),
        games=f["site"].n_unique(),
        loss=losses(y, q).mean(),
        worst_pp=max_calibration_error(reliability(y, q)),
    )


def select():
    deep = load([CAL], folder=ROOT / "calibrate")
    games = load([CAL], folder=BASE, games=True)
    if not games["site"].equals(load([CAL], games=True, columns=["site"])["site"]):
        raise ValueError("September roster changed")
    # Keep depth adaptation separate from the first calibration fit.
    ranking = pl.int_range(pl.len()) % COUNT
    combined = games.filter(ranking.is_between(600, 899))["site"]
    ids = set(deep["site"]) | set(combined)
    if len(ids) != WINDOWS * 400:
        raise ValueError("Calibration samples overlap")
    shallow = load([CAL], folder=BASE).filter(~pl.col("site").is_in(list(ids)))
    clocks = turns(games.filter(~pl.col("site").is_in(combined.implode())))
    frames = [played(load([TEST], folder=V6 / f"d{d}-k10-n100-classical")) for d in (6, 12)]
    keys = ["site", "ply_index", "fen", "result"]
    if not frames[0].select(keys).equals(frames[1].select(keys)):
        raise ValueError("Different October positions")
    seen = (
        set(load(TRAIN, games=True, folder=BASE, columns=["site"])["site"])
        | set(load(TRAIN, games=True, folder=EXTRA, columns=["site"])["site"])
        | set(games["site"])
    )
    if not seen.isdisjoint(frames[0]["site"]):
        raise ValueError("Development overlap")
    runs = {}
    bundles = {}
    stats = {}
    for mode in MODES:
        saved = json.loads((ROOT / f"{mode}-fit.json").read_text())
        b = saved["model"]
        if mode == "short":
            b = {**bundles["same.standard"], **b}
        stats[mode] = saved["stats"]
        params = settings(b, shallow, deep, clocks)
        designs = [
            correction(f, design(f, base_logits(b["score"], f)) @ b["lichess"]["score"])
            for f in frames
        ]
        for kind, param in params.items():
            name = mode + "." + kind
            pred = [bounded(f, x @ param) for x, f in zip(designs, frames, strict=True)]
            scores = [metric(f, q) for f, q in zip(frames, pred, strict=True)]
            runs[name] = dict(
                shallow=scores[0], deep=scores[1], mean_loss=np.mean([s["loss"] for s in scores])
            )
            bundles[name] = b | dict(lichess=b["lichess"] | dict(correction=param))
        print(mode, runs[mode + ".standard"], flush=True)
    winner = min(runs, key=lambda k: runs[k]["mean_loss"])
    best = bundles[winner]
    # The short fit is a score-only control. Its three auxiliary models are the same-game fit.
    best["chesscom"] = calibration(
        best,
        pl.read_parquet("data/v5/chess-fit.parquet"),
        pl.read_parquet("data/v5/chess-fit.turns.parquet"),
    )
    write_json(OUT, best)
    lock = dict(
        selected=winner,
        files={str(p): sha(p) for p in [*FILES, OUT]},
        candidates={mode: sha(ROOT / f"{mode}-fit.json") for mode in MODES},
    )
    # Recalibrate the frozen v6 trees on the same classical positions to isolate tree fitting.
    baseline = json.loads(FILES[2].read_text())
    source = played(shallow)
    matched = calibrate_score(source, base_logits(baseline["score"], source))
    variants = {name: b["lichess"] for name, b in bundles.items()}
    variants["v6.matched"] = dict(score=matched, correction=IDENTITY)
    write_json(ROOT / "variants.json", variants)
    lock["calibrations"] = sha(ROOT / "variants.json")
    write_json(ROOT / "selection.json", dict(stats=stats, runs=runs, lock=lock))
    print(winner, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("step", choices=[*MODES, "select"])
    args = p.parse_args()
    if args.step == "select":
        select()
    else:
        fit(args.step)
