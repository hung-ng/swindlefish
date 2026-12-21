"""Post-hoc check of the refits on other affected turns in the held-out games."""

import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import polars as pl
from compact_reports import write_report
from extension_clocks import forecasts, summary
from extension_sample import ROOT, WINDOWS, eligible, read, roster
from next_clock_scope import select
from rows_v6 import Search, replay

from swindlefish.winprob.v5 import enrich


def window(i):
    rows = []
    with Search(16) as sf:
        sf.send("setoption name Use NNUE value false")
        sf.evaluate = lru_cache(12000)(sf.evaluate)
        for text in read(ROOT / f"{i}.zst"):
            g = eligible(text)
            picks = select(g)
            if picks:
                turns = replay(g | {"termination": "Normal"}, sf, 12, 2, selected=sorted(picks))
                rows.extend(dict(**r, subset=picks[r["ply_index"]]) for r in turns)
    print(i, len(rows), flush=True)
    return rows


def run():
    roster()
    params = json.loads(Path("docs/extension-clocks.json").read_text())["params"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        parts = list(pool.map(window, range(WINDOWS)))
    f = enrich(pl.DataFrame([r for group in parts for r in group], infer_schema_length=None))
    if f["stm_clock"].min() < 3 or f["increment"].max() != 0 or f["flagged"].any():
        raise ValueError("Wrong scope")
    estimates = forecasts(f, params)
    result = {}
    for name in ("opponent", "transition"):
        mask = f["subset"].to_numpy() == name
        if f.filter(mask)["site"].n_unique() != int(mask.sum()):
            raise ValueError("Repeated game within group")
        result[name] = summary(f, estimates, mask)
    f.write_parquet(ROOT / "scope.parquet")
    write_report(Path("docs/extension-scope.json"), result)


if __name__ == "__main__":
    run()
