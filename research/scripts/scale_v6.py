"""Separate the effect of game selection from the effect of training size."""

from __future__ import annotations

import argparse
import json

import numpy as np
import polars as pl
from fit_v5 import classifier
from fit_v6 import DATA, OUT, load
from sample_v6 import CAL, ROOT, TEST, TRAIN, WINDOWS, key
from validate_v5 import compare

from swindlefish.winprob.v5 import MONOTONE, base_logits
from swindlefish.winprob.v6 import BOARD, calibrate_score, forecasts

CACHE = ROOT / "scale.json"


def samples():
    # Keep every tagged game. Match its count within each archive window with
    # a sample drawn without looking at the tag, using a separate shuffle.
    tagged = []
    broad = []
    for month in TRAIN:
        for index in range(WINDOWS):
            path = DATA / f"{month}-{index}.parquet"
            f = pl.read_parquet(
                path, columns=[*BOARD, "tagged", "result", "flagged", "site"]
            ).filter(~pl.col("flagged"))
            tagged.append(f.filter(pl.col("tagged")))
            n = tagged[-1]["site"].n_unique()
            ids = sorted(f["site"].unique(), key=lambda x: key("scale:" + x))[:n]
            broad.append(f.filter(pl.col("site").is_in(ids)))
    return {
        "tagged": pl.concat(tagged, how="vertical_relaxed"),
        "broad": pl.concat(broad, how="vertical_relaxed"),
    }


def fit():
    out = {}
    for name, f in samples().items():
        print(name, len(f), flush=True)
        model = classifier(f, BOARD, f["result"].to_numpy(), 300, 95, MONOTONE | {"gap": 1}, 360)
        out[name] = dict(games=f["site"].n_unique(), rows=len(f), score=model)
    CACHE.write_text(json.dumps(out, allow_nan=False, separators=(",", ":")))


def run():
    full = json.loads(OUT.read_text())
    small = json.loads(CACHE.read_text())
    valid = load([CAL]).filter(~pl.col("flagged"))
    result = {}
    for name, model in small.items():
        result[name] = {k: model[k] for k in ("games", "rows")}
        score = model["score"]
        c = calibrate_score(valid, base_logits(score, valid))
        small[name] = full | dict(score=score, lichess=full["lichess"] | dict(score=c))
    for group, folder in [("october", "d6-k10-n500"), ("october12", "d12-k10-n100")]:
        f = load([TEST], folder=ROOT / folder).filter(~pl.col("flagged"))
        y = f["result"].to_numpy()
        pred = {k: forecasts(m, f)[0] for k, m in (small | {"full": full}).items()}
        result[group] = {}
        for region, mask in [
            ("all", np.ones(len(f), bool)),
            ("tagged", f["tagged"].to_numpy()),
            ("untagged", ~f["tagged"].to_numpy()),
        ]:
            result[group][region] = {
                a + "_to_" + b: compare(f.filter(mask), y[mask], pred[a][mask], pred[b][mask])
                for a, b in [("tagged", "broad"), ("broad", "full"), ("tagged", "full")]
            }
    (ROOT / "scale-results.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["fit", "test"])
    args = parser.parse_args()
    fit() if args.stage == "fit" else run()
