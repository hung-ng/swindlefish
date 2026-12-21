"""Compare search settings and frozen neural blends on identical positions."""

from __future__ import annotations

import json

import numpy as np
import polars as pl
from fit_v5 import OUTPUT
from sample_v5 import ROOT
from scipy.special import expit, logit
from validate_v5 import compare, tree4

from swindlefish.winprob.fit import fit
from swindlefish.winprob.v5 import forecasts

KEY = ["site", "ply_index", "fen"]
DEEP = "d12-single-h16-n40-o150-2026-11"


def played(name):
    return pl.read_parquet(ROOT / f"{name}.parquet").filter(~pl.col("flagged"))


def paired(left, right):
    aligned = left.select(KEY).join(right, on=KEY, validate="1:1", maintain_order="left")
    if len(aligned) != len(left) or not left["result"].equals(aligned["result"]):
        raise ValueError("Pair mismatch")
    return aligned


def add_network(frame, network):
    shared = frame.join(
        network.select(*KEY, "blind", "cond"), on=KEY, validate="1:1", maintain_order="left"
    )
    if len(shared) != len(frame):
        raise ValueError("Missing neural scores")
    return shared


def z(p):
    return logit(np.clip(p, 0.001, 0.999))


def mix(frame, model, weights):
    p = weights[0] + weights[1] * z(model)
    if len(weights) > 2:
        p += weights[2] * z(frame["cond"].to_numpy())
    return expit(p)


def matched(first, second, bundle):
    y = first["result"].to_numpy()
    second = paired(first, second)
    a, b = tree4(first), tree4(second)
    c, d = forecasts(bundle, first)[0], forecasts(bundle, second)[0]
    return {
        "v4": compare(first, y, a, b),
        "v5": compare(first, y, c, d),
        "v4_change_over_5pp": (abs(a - b) > 0.05).mean(),
        "v5_change_over_5pp": (abs(c - d) > 0.05).mean(),
        "mean_abs_cp_change": (first["ev_cp"] - second["ev_cp"]).abs().mean(),
    }


def hybrid(frame, weights):
    p = tree4(frame)
    base = mix(frame, p, weights["base"])
    q = mix(frame, p, weights["cond"])
    y = frame["result"].to_numpy()
    out = {"vs_frozen_v4": compare(frame, y, p, q), "vs_calibrated": compare(frame, y, base, q)}
    for name, mask in [
        ("under_10", frame["stm_clock"] <= 10),
        ("opening", frame["ply"] <= 10),
        ("late", frame["ply"] >= 60),
        ("large_gap", abs(frame["gap"]) > 250),
        ("tagged", frame["tagged"]),
    ]:
        mask = mask.to_numpy()
        if mask.any():
            out[name] = compare(frame.filter(mask), y[mask], base[mask], q[mask])
    return out


def fit_hybrid(frame):
    a = z(tree4(frame))
    b = z(frame["cond"].to_numpy())
    params = {}
    for k, x in [("base", a[:, None]), ("cond", np.c_[a, b])]:
        coef, bias = fit(x, frame["result"].to_numpy())
        params[k] = [float(bias), *coef.tolist()]
    return params


def main():
    bundle = json.loads(OUTPUT.read_text())
    result = json.loads((ROOT / "results.json").read_text())
    weights = {k: result["neural"]["v4"][k]["coefficients"] for k in ["base", "cond"]}
    deep = played("neural-d12-2026-11")
    shallow = add_network(played("d8-single-h16-n40-o150-2026-11"), deep)
    original_hash = played("d8-single-h2-n40-o150-2026-11")
    full = played("full-2026-11")
    if not set(deep["site"]).isdisjoint(full["site"]):
        raise ValueError("Repeated pilot games")
    fresh = played("neural-d12-fresh")
    out = {
        "depth_8_to_12": matched(shallow, deep, bundle),
        "hash_2_to_16": matched(original_hash, shallow, bundle),
        "white_to_black": matched(
            played("d12-white-h16-n1-2026-11"), played("d12-black-h16-n1-2026-11"), bundle
        ),
        "pilot_all": hybrid(full, weights),
        "repeat_depth8": hybrid(shallow, weights),
        "repeat_depth12": hybrid(deep, weights),
        "fresh": hybrid(fresh, weights),
    }
    # The depth-12 refit only uses the April and July training windows.
    train = pl.concat(
        [played(f"neural-train12-{m}") for m in ["2026-04", "2026-07"]], how="vertical_relaxed"
    )
    if not set(train["site"]).isdisjoint(set(deep["site"]) | set(fresh["site"])):
        raise ValueError("Overlapping refit games")
    refit = fit_hybrid(train)
    out["refit"] = {
        "training_positions": len(train),
        "weights": refit,
        "repeat_depth12": hybrid(deep, refit),
        "fresh": hybrid(fresh, refit),
    }
    (ROOT / "depth.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
