"""Run the broader, annotation-independent December check or replay November offline."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import urllib.request
from pathlib import Path

import numpy as np
import polars as pl
from depth_v5 import hybrid, paired
from extract_games import MONTH_SOURCE_TEMPLATE
from fit_v3_gates import WORST_DECILE_BAR_PP, disagreement_check, reference_predictions
from fit_v5 import OUTPUT
from sample_v5 import ROOT
from scipy.special import expit
from validate_v5 import benchmark, tree4

from swindlefish.winprob.fit import max_calibration_error, reliability
from swindlefish.winprob.v5 import forecasts

LOCK = Path("docs/v5-freeze.json")
MONTH = "2026-12"


def verify(lock):
    for path, digest in lock["files"].items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{path} differs from the frozen candidate")


def checks(frame, bundle):
    g = frame.filter(~pl.col("flagged"))
    y = g["result"].to_numpy()
    refs = reference_predictions(g["eval_scalar"].to_numpy())
    output = {}
    v34 = expit(g["v34_logit"].to_numpy())
    v34 = np.clip(v34, np.where(g["can_lose"], 0.0, 0.5), np.where(g["can_win"], 1.0, 0.5))
    for name, p in [("v34", v34), ("v4", tree4(g)), ("v5", forecasts(bundle, g)[0])]:
        bins = reliability(y, p)
        worst = max_calibration_error(bins)
        output[name] = {
            "deciles": bins,
            "worst_pp": worst,
            "within_bar": worst <= WORST_DECILE_BAR_PP,
            "disagreement": {
                k: disagreement_check(g["site"].to_numpy(), y, p, q) for k, q in refs.items()
            },
        }
    return output


def run(script, *args):
    subprocess.run(
        [sys.executable, str(Path(__file__).with_name(script + ".py")), *args], check=True
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["rehearse", "december"])
    parser.add_argument("--neural", action="store_true", help="Also evaluate the frozen hybrid")
    args = parser.parse_args()
    lock = json.loads(LOCK.read_text())
    verify(lock)
    pending = args.mode == "december"
    month = MONTH if pending else "2026-11"
    source = "d12-single-h16-n250" if pending else "d12-single-h16-n40-o150"
    data = ROOT / f"{source}-{month}.parquet"
    out = ROOT / (args.mode + ("-neural" if args.neural else "") + ".json")
    if pending:
        if out.exists():
            raise FileExistsError(f"Previous result at {out}")
        with urllib.request.urlopen(
            "https://database.lichess.org/standard/list.txt", timeout=30
        ) as r:
            published = r.read().decode().splitlines()
        if MONTH_SOURCE_TEMPLATE.format(month=month) not in published:
            raise SystemExit("December has not been published. No games were read.")
        run("sample_v5", "collect", month, "--per-window", "250", "--phase", "0.413")
        run("sample_v5", "score", month, "--per-window", "250", "--depth", "12", "--hash-mb", "16")
        run("v5_rows", month, "--source", source)
    f = pl.read_parquet(data)
    if f["site"].n_unique() != (2000 if pending else 320):
        raise ValueError("Incomplete evaluation sample")
    for pattern in ["base-*.parquet", "d8-single-h2-n150-2026-0?.parquet", "openings/*.parquet"]:
        for path in ROOT.glob(pattern):
            if not set(pl.read_parquet(path, columns=["site"])["site"]).isdisjoint(f["site"]):
                raise ValueError(f"Repeated training game in {path}")
    bundle = json.loads(OUTPUT.read_text())
    result = {
        "month": month,
        "frozen": lock,
        "broader_sample": checks(f, bundle),
        "scores": benchmark(
            f, pl.read_parquet(data.with_suffix(".turns.parquet")), bundle, "lichess"
        ),
    }
    if args.neural:
        if pending:
            run(
                "temporal_v5",
                "--source",
                source,
                "--months",
                month,
                "--prefix",
                "neural-d12",
                "--stride",
                "1",
            )
        network = pl.read_parquet(ROOT / f"neural-d12-{month}.parquet")
        aligned = paired(f.filter(~pl.col("flagged")), network)
        result["hybrid"] = hybrid(aligned, lock["hybrid"])
    out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(out)


if __name__ == "__main__":
    main()
