"""Compare frozen curves, the timeout adjustment and optional human models on matched rows."""

from __future__ import annotations

import argparse
import hashlib
import json
from functools import cache
from pathlib import Path

import numpy as np
import polars as pl
from build_history_rows import mate_level_rows
from fit_v5 import OUTPUT, TRAIN
from sample_v5 import ROOT
from scipy.special import expit, logit

from swindlefish.winprob.fit import build_features, fit, predict
from swindlefish.winprob.trees import guard_mate, predict_logit
from swindlefish.winprob.v5 import forecasts


def losses(y, p):
    p = np.clip(p, 1e-8, 1 - 1e-8)
    return -y * np.log(p) - (1 - y) * np.log1p(-p)


def decile_error(y, p, w):
    # Equal counts per group. Weight within each group when estimating per decision.
    groups = np.array_split(np.argsort(p, kind="stable"), min(10, len(y)))
    errors = [abs(np.average(p[g] - y[g], weights=w[g])) for g in groups]
    return float(max(errors))


def compare(f, y, p, q, weight=None):
    w = np.ones(len(y)) if weight is None else weight
    a, b = losses(y, p), losses(y, q)
    d = b - a
    delta = np.average(d, weights=w)
    g = np.unique(f["site"].to_numpy(), return_inverse=True)[1]
    se = np.linalg.norm(np.bincount(g, weights=w * (d - delta))) / w.sum()
    return {
        "games": int(g.max() + 1),
        "rows": len(f),
        "reference": np.average(a, weights=w),
        "candidate": np.average(b, weights=w),
        "delta": delta,
        "ci": [delta - 1.96 * se, delta + 1.96 * se],
        "bias": np.average(q - y, weights=w),
        "reference_bias": np.average(p - y, weights=w),
        "worst_decile": decile_error(y, q, w),
        "reference_worst_decile": decile_error(y, p, w),
    }


@cache
def deployed_model():
    return json.loads(OUTPUT.with_name("modelV4.json").read_text())


def tree4(f):
    model = deployed_model()
    names = model["features"]
    logits = predict_logit(model, f.select(names).to_numpy().astype(float))
    mate = f["is_mate"].to_numpy().astype(bool)
    if mate.any():
        level = mate_level_rows(
            f.filter(mate), json.loads(Path("data/v34_report.json").read_text())
        )
        floor = predict_logit(model, level.select(names).to_numpy().astype(float))
        logits[mate] = guard_mate(logits[mate], floor, np.sign(f["eval_scalar"].to_numpy()[mate]))
    p = expit(logits)
    return np.clip(p, np.where(f["can_lose"], 0.0, 0.5), np.where(f["can_win"], 1.0, 0.5))


def opening(frame, model):
    # One observation per game. Recover White's score and pregame ratings.
    g = frame.unique(subset="site", keep="first", maintain_order=True)
    white = g["ply"].to_numpy() % 2 == 0
    y = np.where(white, g["result"].to_numpy(), 1 - g["result"].to_numpy())
    gap = g["gap"].to_numpy() * np.where(white, 1, -1) / 400
    fast = (g["base_seconds"].to_numpy() + 40 * g["increment"].to_numpy()) < 180
    q = predict(np.c_[gap, gap * fast, fast], np.array(model["coefficients"]), model["intercept"])
    return compare(g, y, np.full(len(g), 0.5), q)


def benchmark(f, turns, bundle, site):
    y = f["result"].to_numpy()
    before = tree4(f)
    p, d, flag, live = forecasts(bundle, f, site)
    played = ~f["flagged"].to_numpy()
    result = {"pregame_vs_even": opening(f, bundle["opening"])}
    duration = f["base_seconds"].to_numpy() + 40 * f["increment"].to_numpy()
    for name, region in [
        ("played", played),
        ("no_tags", played & ~f["tagged"].to_numpy()),
        ("tagged", played & f["tagged"].to_numpy()),
        ("gap250", played & (abs(f["gap"].to_numpy()) > 250)),
        ("close", played & (abs(f["gap"].to_numpy()) <= 100)),
        ("low_time", played & (f["stm_clock"].to_numpy() <= 10)),
        ("bullet", played & (duration < 180)),
        ("blitz", played & (duration >= 180) & (duration < 480)),
        ("slower", played & (duration >= 480)),
        ("opening", played & (f["ply"].to_numpy() <= 10)),
        ("late", played & (f["ply"].to_numpy() >= 60)),
    ]:
        if region.any():
            result[name] = compare(f.filter(region), y[region], before[region], p[region])
    weights = f["weight"].to_numpy()
    result["live_all_turns"] = compare(f, y, before, live, weights)
    result["flag_adjustment"] = compare(f, y, p, live, weights)
    result["played_by_turn"] = compare(
        f.filter(played), y[played], before[played], p[played], weights[played]
    )
    # Score the actual three-way distribution separately from expected points.
    actual = np.where(y == 1, p - d / 2, np.where(y == 0, 1 - p - d / 2, d))
    result["wdl"] = {
        "loss": float(-np.log(np.clip(actual[played], 1e-8, 1)).mean()),
        "draw": d[played].mean(),
        "observed_draw": (y[played] == 0.5).mean(),
    }
    live_draw = d * (1 - flag) + flag * (~f["can_lose"].to_numpy())
    observed = np.where(
        y == 1, live - live_draw / 2, np.where(y == 0, 1 - live - live_draw / 2, live_draw)
    )
    result["wdl_live"] = {
        "loss": np.average(-np.log(np.clip(observed, 1e-8, 1)), weights=weights),
        "draw": np.average(live_draw, weights=weights),
        "observed_draw": np.average(y == 0.5, weights=weights),
    }
    if turns is not None:
        from swindlefish.winprob.v5 import evaluate

        flags = expit(evaluate(bundle["flag"], turns))
        truth = turns["flagged"].to_numpy()
        cut = turns["stm_clock"].to_numpy() < 3
        result["timeout"] = {
            "decisions": len(turns),
            "actual": truth.mean(),
            "model": flags.mean(),
            "brier": ((flags - truth) ** 2).mean(),
            "under3": int(cut.sum()),
            "observed_under3": truth[cut].mean() if cut.any() else None,
            "predicted_under3": flags[cut].mean() if cut.any() else None,
        }
    c = json.loads(Path("data/winprob_fit.json").read_text())
    x = build_features(
        *(
            f[k].to_numpy().astype(float)
            for k in ["eval_scalar", "stm_rating", "opp_rating", "stm_clock", "opp_clock"]
        ),
        f["is_mate"].to_numpy().astype(bool),
    )
    for name, score in [
        ("app_v2", predict(x, np.asarray(c["coefficients"]), c["intercept"])),
        ("v34", expit(f["v34_logit"].to_numpy())),
    ]:
        score = np.clip(score, np.where(f["can_lose"], 0.0, 0.5), np.where(f["can_win"], 1.0, 0.5))
        result[name] = losses(y[played], score[played]).mean()
    return result


def join_probes(kind, judge=None):
    frames = []
    for month in ["2026-04", "2026-07", "2026-11"]:
        if kind == "neural":
            f = pl.read_parquet(
                judge if judge and month == "2026-11" else ROOT / f"neural-{month}.parquet"
            )
        else:
            extra = pl.read_ndjson(ROOT / f"human-d7-{month}.jsonl", infer_schema_length=None)
            rows = pl.read_parquet(ROOT / f"d8-single-h2-n150-{month}.parquet")
            f = rows.join(extra, on=["site", "ply_index"], validate="1:1")
            if len(f) != len(
                rows.filter(~pl.col("flagged") & (pl.col("stm_legal_moves") > 1)).gather_every(6)
            ):
                raise ValueError("Incomplete human pilot")
        frames.append(f.with_columns(pl.lit(month == "2026-11").alias("test")))
    data = pl.concat(frames, how="diagonal_relaxed")
    if not set(data.filter(pl.col("test"))["site"]).isdisjoint(
        data.filter(~pl.col("test"))["site"]
    ):
        raise ValueError("Probe game overlap")
    return data


def probe(kind, bundle, judge=None):
    f = join_probes(kind, judge)
    test = f["test"].to_numpy()
    y = f["result"].to_numpy()
    p4 = tree4(f)
    p5 = forecasts(bundle, f)[0]
    if judge and "fresh" in judge.name:
        p5[test] = forecasts(bundle, f.filter(test), "chesscom")[0]
    result = {}

    def z(p):
        return logit(np.clip(p, 0.001, 0.999))

    def run(label, target, control, extras):
        ref = None
        output = {}
        for name, cols in [("base", []), *extras.items()]:
            x = np.column_stack([*control, *cols])
            coef, bias = fit(x[~test], target[~test])
            q = predict(x[test], coef, bias)
            if name == "blind":
                blind = q
            if name == "cond":
                output["clock_vs_blind"] = compare(f.filter(test), target[test], blind, q)
            if ref is None:
                ref = q
            output[name] = compare(f.filter(test), target[test], ref, q)
            output[name]["coefficients"] = [float(bias), *coef.tolist()]
        result[label] = output

    if kind == "neural":
        extras = {k: [z(f[k].to_numpy())] for k in ["blind", "cond"]}
        for k in extras:
            result[k] = losses(y[test], f[k].to_numpy()[test]).mean()
    else:

        def col(name):
            return f[name].to_numpy().astype(float)

        extras = {k: [col(k)] for k in ["uniform", "mass", "severity"]}
        extras["all"] = [col(k) for k in ["uniform", "mass", "severity", "entropy", "log_k"]]
        extras["all"].append(col("severity") * np.log1p(col("stm_clock")))
        run(
            "narrowness",
            col("mistake"),
            [col("stm_rating"), np.log1p(col("stm_clock")), col("ev_cp")],
            {"log_k": [col("log_k")], "log_k_and_entropy": [col("log_k"), col("entropy")]},
        )
        run(
            "mistake",
            col("mistake"),
            [col("log_k"), col("stm_rating"), np.log1p(col("stm_clock")), col("ev_cp")],
            {**extras, "entropy": [col("entropy")]},
        )
        t = f.filter(test)
        lure = t.filter(pl.col("bait"))
        result["lures"] = {
            "positions": len(t),
            "offered": len(lure),
            "taken": lure["taken"].sum(),
            "punished": lure["punished"].sum(),
            "replies": lure["punished"].count(),
        }
        deep = f.filter(pl.col("unstable").is_not_null())
        result["depth"] = {
            str(g): [len(a), a["deeper_flip"].mean()]
            for g in [True, False]
            if len(a := deep.filter(pl.col("unstable") == g))
        }
    run("v4", y, [z(p4)], extras)
    run("v5", y, [z(p5)], extras)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sets", nargs="+")
    parser.add_argument("--model", type=Path, default=OUTPUT)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    bundle = json.loads(args.model.read_text())
    result = {"model_sha256": hashlib.sha256(args.model.read_bytes()).hexdigest()}
    train = set()
    for path in [
        *ROOT.glob("base-*.parquet"),
        *[ROOT / (p + ".parquet") for p in [*TRAIN, "chess-fit"]],
    ]:
        train.update(pl.read_parquet(path, columns=["site"])["site"])
    for name in args.sets:
        if name.startswith("neural-"):
            path = ROOT / (name + ".parquet")
            if not train.isdisjoint(pl.read_parquet(path, columns=["site"])["site"]):
                raise ValueError("overlapping probe games")
            stats = probe("neural", bundle, path)
        elif name in ("neural", "human"):
            test = join_probes(name).filter(pl.col("test"))
            if not train.isdisjoint(test["site"]):
                raise ValueError("overlapping probe games")
            stats = probe(name, bundle)
        else:
            f = pl.read_parquet(ROOT / (name + ".parquet"))
            if not train.isdisjoint(f["site"]):
                raise ValueError("overlapping games")
            turns = pl.read_parquet(ROOT / (name + ".turns.parquet"))
            stats = benchmark(
                f,
                turns,
                bundle,
                "chesscom" if name.startswith("chess-") or name.endswith("fresh") else "lichess",
            )
        result[name] = stats
        print(name, stats.get("played", stats.get("v5")), flush=True)
    args.out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
