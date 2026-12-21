"""Check the other played turns changed by the no-increment adjustment."""

import json
from functools import lru_cache
from pathlib import Path

import polars as pl
from next_fresh import check
from next_fresh_sample import ROOT, WINDOWS, eligible, validate
from next_score import save
from rows_v6 import Search, replay
from sample_v6 import key, read

from swindlefish.winprob.v5 import enrich


def select(g):
    if g["increment"] != 0:
        return {}
    groups = {"opponent": [], "transition": []}
    for i in range(1, len(g["moves"])):
        own = g["base_seconds"] if i == 1 else g["clock"][i - 2]
        opp = g["clock"][i - 1]
        if own >= 3 and min(own, opp) < 10:
            groups["opponent" if opp < 3 else "transition"].append(i)
    return {
        min(choices, key=lambda p: key(f"clock-scope:{g['site']}:{p}")): name
        for name, choices in groups.items()
        if choices
    }


def run():
    validate()
    rows = []
    with Search(16) as sf:
        sf.send("setoption name Use NNUE value false")
        sf.evaluate = lru_cache(12000)(sf.evaluate)
        for i in range(WINDOWS):
            for raw in read(ROOT / f"{i}.zst"):
                g = eligible(raw)
                selected = select(g)
                if selected:
                    for row in replay(
                        g | {"termination": "Normal"}, sf, 12, 2, selected=sorted(selected)
                    ):
                        rows.append(dict(**row, group=selected[row["ply_index"]]))
            print(i, len(rows), flush=True)
    f = enrich(pl.DataFrame(rows, infer_schema_length=None))
    weights = json.loads(Path("docs/next-time.json").read_text())["score_weights"]
    result = {}
    for name in ("opponent", "transition"):
        part = f.filter(pl.col("group") == name)
        if part["site"].n_unique() != len(part) or part["stm_clock"].min() < 3:
            raise ValueError("Wrong clock subset")
        result[name] = check(part, weights)["simple"]
    save("clock-scope", result)


if __name__ == "__main__":
    run()
