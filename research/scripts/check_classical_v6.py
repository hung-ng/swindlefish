"""Check engine parity and isolate the evaluator change on matched positions."""

from __future__ import annotations

import json

import polars as pl
from fit_v6 import OUT, load, turns
from mistake_rows import candidates
from rows_v6 import Search
from sample_v6 import ROOT, TEST
from validate_v5 import compare, tree4
from validate_v6 import align, analyse
from wasm_v6 import SAVED

from swindlefish.winprob.v5 import forecasts as v5
from swindlefish.winprob.v6 import forecasts


def parity():
    cached = json.loads(SAVED.read_text())
    if len(cached) != 48:
        raise ValueError("Missing parity positions")
    with Search(16) as engine:
        engine.send("setoption name Use NNUE value false\nsetoption name MultiPV value 20")
        for row in cached:
            actual = [list(x) for x in candidates(engine, row["fen"], 12)]
            if actual != row["wasm"]:
                raise ValueError("Different native and WASM candidates")
    return len(cached)


def main():
    folder = ROOT / "d12-k10-n100-classical"
    games = load([TEST], games=True, folder=folder)
    previous = load([TEST], folder=ROOT / "d12-k10-n100")
    f = load([TEST], folder=folder)
    keys = ["site", "ply_index", "fen", "result", "flagged", "weight"]
    if not f.select(keys).equals(previous.select(keys)):
        raise ValueError("Unmatched searches")
    bundle = json.loads(OUT.read_text())
    old = json.loads(OUT.with_name("modelV5.json").read_text())
    out = analyse(f, turns(games), bundle, old, "lichess")
    series = []
    for sample in (previous, f):
        frame = align(sample.filter(~pl.col("flagged")))
        series.append(dict(v4=tree4(frame), v5=v5(old, frame)[0], v6=forecasts(bundle, frame)[0]))
    out["nnue_to_classical"] = {
        k: compare(frame, frame["result"].to_numpy(), series[0][k], p) for k, p in series[1].items()
    }
    out["exact_wasm_matches"] = parity()
    (ROOT / "classical-results.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")
    print(out["played"])


if __name__ == "__main__":
    main()
