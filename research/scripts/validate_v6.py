"""Score frozen app exports on the same decisions, including the final unplayed turn."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import polars as pl
from build_history_rows import reference_logits
from fit_v6 import OUT, load, turns
from sample_v6 import CAL, ROOT, TEST, TRAIN
from scipy.special import expit
from validate_v5 import compare, opening, tree4

from swindlefish.winprob.fit import max_calibration_error, reliability
from swindlefish.winprob.history import FEATURE_NAMES
from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v5 import forecasts as v5
from swindlefish.winprob.v6 import forecasts, probability


def align(f):
    v34, _ = reference_logits(f, json.loads(Path("data/v34_report.json").read_text()))
    return f.with_columns(
        pl.Series("v34_logit", v34), *[pl.col(k).cast(pl.Float32) for k in FEATURE_NAMES]
    )


def outcome_loss(y, p, d):
    return -np.log(
        np.clip(np.where(y == 1, p - d / 2, np.where(y == 0, 1 - p - d / 2, d)), 1e-8, 1)
    )


def analyse(f, decisions, bundle, old, site):
    f = align(f)
    y = f["result"].to_numpy()
    before = tree4(f)
    p5, d5, flags5, live5 = v5(old, f, site)
    p, d, flags, live = forecasts(bundle, f, site)
    played = ~f["flagged"].to_numpy()
    w = f["weight"].to_numpy()
    gap = np.abs(f["gap"].to_numpy())
    base = f["base_seconds"].to_numpy() + 40 * f["increment"].to_numpy()
    tagged = f["tagged"].to_numpy()
    clock = f["stm_clock"].to_numpy()
    ply = f["ply"].to_numpy()
    regions = {
        "played": played,
        "tagged": tagged,
        "untagged": ~tagged,
        "gap250": gap > 250,
        "close": gap <= 100,
        "opening": ply <= 10,
        "late": ply >= 60,
        "low_time": clock <= 10,
        "bullet": base < 180,
        "blitz": (base >= 180) & (base < 480),
        "slower": base >= 480,
    }
    if "both_new" in f.columns:
        regions["both_new"] = f["both_new"].to_numpy()
    out = {}
    for name, mask in regions.items():
        select = played & mask
        if select.any():
            out[name] = compare(f.filter(select), y[select], before[select], p[select])
    part = f.filter(played)
    out["vs_v5"] = compare(part, y[played], p5[played], p[played])
    v34 = np.clip(
        expit(f["v34_logit"].to_numpy()),
        np.where(f["can_lose"], 0.0, 0.5),
        np.where(f["can_win"], 1.0, 0.5),
    )
    out["vs_v34"] = compare(part, y[played], v34[played], p[played])
    if "window" in f.columns:
        out["windows"] = []
        for index in sorted(f["window"].unique()):
            mask = played & (f["window"].to_numpy() == index)
            out["windows"].append(compare(f.filter(mask), y[mask], before[mask], p[mask]))
    out["per_turn"] = compare(part, y[played], before[played], p[played], w[played])
    out["live_vs_v4"] = compare(f, y, before, live, w)
    out["live_vs_v5"] = compare(f, y, live5, live, w)
    out["flag_effect"] = compare(f, y, p, live, w)
    out["opening_prior"] = opening(f, bundle["opening"])
    out["calibration"] = {}
    for name, forecast in [("v4", before), ("v5", p5), ("v6", p)]:
        curve = reliability(y[played], forecast[played])
        out["calibration"][name] = dict(worst_pp=max_calibration_error(curve), bins=curve)
    out["draws"] = {"observed": (y[played] == 0.5).mean()}
    for name, q, draw, risk, all_p in [("v5", p5, d5, flags5, live5), ("v6", p, d, flags, live)]:
        all_d = draw * (1 - risk) + risk * (~f["can_lose"].to_numpy())
        out["draws"][name] = dict(
            predicted=draw[played].mean(),
            loss=outcome_loss(y, q, draw)[played].mean(),
            live_loss=np.average(outcome_loss(y, all_p, all_d), weights=w),
        )
    truth = decisions["flagged"].to_numpy()
    pred5 = expit(evaluate(old["flag"], decisions))
    pred6 = probability(evaluate(bundle["flag"], decisions), bundle[site]["flag"])
    for key, m in [
        ("timeout", np.ones(len(truth), bool)),
        ("under3", decisions["stm_clock"].to_numpy() < 3),
    ]:
        out[key] = dict(
            turns=int(m.sum()),
            observed=truth[m].mean(),
            v5=pred5[m].mean(),
            v6=pred6[m].mean(),
            brier_v5=((pred5[m] - truth[m]) ** 2).mean(),
            brier_v6=((pred6[m] - truth[m]) ** 2).mean(),
        )
    return out


def main():
    stats = json.loads((ROOT / "fit.json").read_text())
    if stats["sha256"] != hashlib.sha256(OUT.read_bytes()).hexdigest():
        raise ValueError("Model changed")
    bundle = json.loads(OUT.read_text())
    old = json.loads(OUT.with_name("modelV5.json").read_text())
    prior = load([*TRAIN, CAL], games=True, columns=["site", "white_id", "black_id"])
    players = set(prior["white_id"]) | set(prior["black_id"])
    training = set(prior["site"]) | set(
        pl.read_parquet("data/v5/chess-fit.parquet", columns=["site"])["site"]
    )
    out = {"fit": stats}
    for name, folder in [("october", ROOT / "d6-k10-n500"), ("october12", ROOT / "d12-k10-n100")]:
        games = load([TEST], games=True, folder=folder)
        f = load([TEST], folder=folder)
        if set(f["site"]) != set(games["site"]) or not training.isdisjoint(f["site"]):
            raise ValueError("Missing or overlapping games")
        if games["site"].n_unique() != len(games):
            raise ValueError("Duplicate games")
        fresh = [
            a not in players and b not in players
            for a, b in games.select("white_id", "black_id").iter_rows()
        ]
        f = f.join(
            games.select("site").with_columns(
                pl.Series("both_new", fresh),
                pl.Series("window", np.repeat(np.arange(8), len(games) // 8)),
            ),
            on="site",
            validate="m:1",
            maintain_order="left",
        )
        print(name, len(f), flush=True)
        out[name] = analyse(f, turns(games), bundle, old, "lichess")
        if name == "october":
            shallow = f
        else:
            keys = ["site", "ply_index", "fen", "result"]
            pairs = shallow.join(f.select(keys), on=keys, how="semi", maintain_order="left")
            if not pairs.select(keys).equals(f.select(keys)) or pairs.unique(
                subset=keys
            ).height != len(f):
                raise ValueError("Depth comparison lost alignment")
            played = ~f["flagged"].to_numpy()
            series = {}
            for label, frame in [("shallow", pairs), ("deep", f)]:
                frame = align(frame.filter(played))
                series[label] = {
                    "v4": tree4(frame),
                    "v5": v5(old, frame)[0],
                    "v6": forecasts(bundle, frame)[0],
                }
            out["depth_effect"] = {
                k: compare(frame, frame["result"].to_numpy(), series["shallow"][k], q)
                for k, q in series["deep"].items()
            }
            out["october_matched6"] = analyse(
                pairs,
                turns(games),
                bundle,
                old,
                "lichess",
            )
    for name, dataset in [
        ("november12", "d12-single-h16-n40-o150-2026-11"),
        ("chess12", "d12-single-h16-n100-fresh"),
    ]:
        f = pl.read_parquet(f"data/v5/{dataset}.parquet")
        if not training.isdisjoint(f["site"]):
            raise ValueError("Overlap")
        t = pl.read_parquet(f"data/v5/{dataset}.turns.parquet")
        out[name] = analyse(f, t, bundle, old, "chesscom" if name == "chess12" else "lichess")
        print(name, len(f), flush=True)
    (ROOT / "results.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
