"""Fit a pregame estimate from both annotated and unannotated game headers."""

from __future__ import annotations

import json
import re

import numpy as np
import polars as pl
from extract_games import MONTH_SOURCE_TEMPLATE
from sample_v5 import ROOT

from swindlefish.data.extract import ineligible_reason, parse_headers
from swindlefish.data.games import parse_time_control
from swindlefish.data.windows import open_windows
from swindlefish.winprob.fit import fit


def collect():
    root = ROOT / "openings"
    root.mkdir(parents=True, exist_ok=True)
    for month in ["2026-04", "2026-07"]:
        if len(list(root.glob(f"fresh-{month}-*.parquet"))) == 8:
            continue
        for w in open_windows(
            MONTH_SOURCE_TEMPLATE.format(month=month), n_windows=8, workers=2, phase=0.327
        ):
            rows = []
            for text in w.games:
                head, _, moves = text.partition("\n\n")
                h = parse_headers(head)
                if ineligible_reason(h) or h.get("SetUp") == "1" or "FEN" in h:
                    continue
                tc = parse_time_control(h.get("TimeControl", ""))
                if (
                    tc is None
                    or len(re.findall(r"\[%clk \d+:\d+:\d+", moves[:420])) < 2
                    or not re.match(r"1\.\s*([^ ]+)", moves)
                ):
                    continue
                score = {"1-0": 1.0, "1/2-1/2": 0.5, "0-1": 0.0}[h["Result"]]
                rows.append((h["Site"], int(h["WhiteElo"]), int(h["BlackElo"]), *tc, score))
            pl.DataFrame(
                rows, schema=["site", "wr", "br", "base", "inc", "y"], orient="row"
            ).write_parquet(root / f"fresh-{month}-{w.index}.parquet")


def fit_opening():
    rows = pl.concat(
        [
            pl.read_parquet(p, columns=["site", "wr", "br", "base", "inc", "y"])
            for month in ("2026-04", "2026-07")
            for p in sorted((ROOT / "openings").glob(f"fresh-{month}-*.parquet"))
        ]
    )
    if rows["site"].n_unique() != len(rows):
        raise ValueError("Duplicate sites")
    gap = (rows["wr"] - rows["br"]).to_numpy() / 400
    fast = (rows["base"] + 40 * rows["inc"]).to_numpy() < 180
    coef, bias = fit(np.c_[gap, gap * fast, fast], rows["y"].to_numpy())
    return {"games": len(rows), "intercept": float(bias), "coefficients": coef.tolist()}


if __name__ == "__main__":
    collect()
    model = fit_opening()
    (ROOT / "opening.json").write_text(json.dumps(model))
    print(model)
