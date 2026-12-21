"""Pin the complete app path to independent Python calculations for both sites."""

from __future__ import annotations

import json

import polars as pl
from fit_v5 import OUTPUT, TRAIN
from generate_v4_goldens import to_pgn
from sample_v5 import ROOT

from swindlefish.winprob.v5 import GEOMETRY, forecasts


def main():
    bundle = json.loads(OUTPUT.read_text())
    f = pl.read_parquet(ROOT / f"{TRAIN[0]}.parquet").filter(~pl.col("flagged"))
    chosen = f.filter(pl.col("is_mate") == 1)["site"].unique(maintain_order=True).head(4).to_list()
    chosen += (
        f.filter((pl.col("increment") > 0) & (pl.col("stm_clock") < 15))["site"]
        .unique(maintain_order=True)
        .head(4)
        .to_list()
    )
    games = pl.read_parquet(ROOT / "d8-single-h2-n150/2026-04-*.parquet")
    cases = []
    for i, g in enumerate(games.filter(pl.col("site").is_in(chosen)).iter_rows(named=True)):
        rows = f.filter(pl.col("site") == g["site"])
        site = "chesscom" if i % 2 else "lichess"
        p, d, flags, live = forecasts(bundle, rows, site)
        g.update(
            site=f"https://{site.replace('chesscom', 'chess.com')}/fixture{i}",
            white_title="",
            black_title="",
        )
        cases.append(
            {
                "pgn": to_pgn(g),
                "site": site,
                "checks": rows.select("ply_index", *GEOMETRY)
                .with_columns(
                    pl.Series("score", p),
                    pl.Series("draw", d * (1 - flags) + flags * (~rows["can_lose"].to_numpy())),
                    pl.Series("flag", flags),
                    pl.Series("live", live),
                )
                .to_dicts(),
            }
        )
    OUTPUT.with_name("goldensV5.json").write_text(
        json.dumps(cases, separators=(",", ":"), allow_nan=False) + "\n"
    )
    print(len(cases), sum(len(g["checks"]) for g in cases))


if __name__ == "__main__":
    main()
