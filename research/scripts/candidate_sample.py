"""Collect a game-disjoint panel for the private browser candidate."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import islice
from pathlib import Path

import polars as pl
import zstandard as zstd
from browser_nnue_v61 import DIGEST, NET
from mistake_rows import label
from next_fresh_sample import GENERAL, MONTH, eligible, prior_ids, select
from next_fresh_sample import ROOT as EARLIER
from next_policy_data import digest, identity, replay
from rows_v6 import ENGINE, Search
from rows_v6 import replay as score_rows
from sample_v6 import MONTH_SOURCE_TEMPLATE, WINDOWS, choose, key, read
from search_depth11 import convert, search

from swindlefish.data.extract import parse_headers
from swindlefish.data.windows import open_windows
from swindlefish.winprob.v5 import enrich

ROOT = Path("data/candidate")
PHASE, COUNT, POLICY = 0.83061, 1500, 200
NETWORK = ENGINE.parent / NET


def fetch():
    ROOT.mkdir(parents=True, exist_ok=True)
    for w in open_windows(
        MONTH_SOURCE_TEMPLATE.format(month=MONTH),
        n_windows=WINDOWS,
        workers=2,
        phase=PHASE,
        frames=1,
        fetch_bytes=10_000_000,
    ):
        path = ROOT / f"{w.index}.zst"
        games = list(islice((p for p in choose(w.games) if eligible(p)), COUNT))
        if len(games) != COUNT:
            raise ValueError("Incomplete window")
        data = zstd.ZstdCompressor(level=2).compress("\0".join(games).encode())
        if path.exists() and path.read_bytes() != data:
            raise ValueError("Archive changed")
        path.write_bytes(data)
        print(path, len(games), flush=True)


def validate():
    seen = {identity(site) for site in prior_ids()}
    for i in range(WINDOWS):
        for text in read(EARLIER / f"{i}.zst"):
            seen.add(identity(parse_headers(text.partition("\n\n")[0])["Site"]))
    prior = len(seen)
    for i in range(WINDOWS):
        games = read(ROOT / f"{i}.zst")
        if len(games) != COUNT:
            raise ValueError("Different roster")
        for text in games:
            g = eligible(text)
            if not g or identity(g["site"]) in seen:
                raise ValueError("Ineligible or previously seen game")
            seen.add(identity(g["site"]))
    return prior


def decisions(game):
    plies = range(1, len(game["moves"]))
    ranked = sorted(plies, key=lambda p: key(f"candidate:{game['site']}:{p}"))
    # Replay only as far as needed. Forced plies drop out before truncation.
    for count in range(2, len(ranked) + 3, 2):
        rows = list(replay(game, dict.fromkeys(ranked[:count], [])))
        if len(rows) >= 2 or count >= len(ranked):
            return sorted(rows, key=lambda r: ranked.index(r["x"]["ply"]))[:2]


def inputs(i):
    paths = [ROOT / f"{i}.zst", Path(__file__), ENGINE, NETWORK, Path("docs/candidate-protocol.md")]
    paths.extend(
        Path("research/scripts") / f"{name}.py"
        for name in (
            "next_fresh_sample",
            "next_policy_data",
            "rows_v6",
            "mistake_rows",
            "search_depth11",
        )
    )
    return {str(p): digest(p) for p in paths}


def window(i):
    table = ROOT / f"{i}.parquet"
    policy = ROOT / f"{i}.jsonl"
    stamp = ROOT / f"{i}.json"
    spec = inputs(i)
    if stamp.exists():
        if json.loads(stamp.read_text()) != dict(
            inputs=spec, table=digest(table), policy=digest(policy)
        ):
            raise ValueError("Stale search")
        return
    rows = []
    with Search(16) as sf, Search(2) as judge, policy.open("w") as output:
        sf.send("setoption name Use NNUE value false")
        sf.evaluate = lru_cache(12000)(sf.evaluate)
        judge.send(
            f"setoption name Use NNUE value true\nsetoption name EvalFile value {NETWORK.resolve()}"
        )
        judge.ready()
        for index, text in enumerate(read(ROOT / f"{i}.zst")):
            g = eligible(text)
            if index < POLICY:
                for row in decisions(g):
                    x = row["x"]
                    fen = x["history"][-1]
                    found, _ = search(sf, fen, 20, "classical", set(x["moves"]), depth=12)
                    row.update(
                        game=identity(g["site"]),
                        sf=convert(found),
                        judge=label(judge, fen, row["played"], 10),
                    )
                    print(json.dumps(row), file=output)
                sf.send("setoption name MultiPV value 1")
            turns, pick = select(g, index)
            if turns:
                n = len(g["moves"])
                if n not in turns:
                    g["termination"] = "Normal"
                out = score_rows(g, sf, 12, 2, selected=[p for p in turns if p < n])
                if [r["ply_index"] for r in out] != turns:
                    raise ValueError("Different clock turns")
                rows.extend(dict(**r, window=i, general=r["ply_index"] == pick) for r in out)
    frame = enrich(pl.DataFrame(rows, infer_schema_length=None))
    if frame["general"].sum() != GENERAL:
        raise ValueError("Missing general turns")
    frame.write_parquet(table)
    stamp.write_text(json.dumps(dict(inputs=spec, table=digest(table), policy=digest(policy))))
    print(i, len(rows), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fetch", "search"])
    if parser.parse_args().mode == "fetch":
        fetch()
    else:
        if digest(NETWORK) != DIGEST:
            raise ValueError("Unexpected judge network")
        print("Prior games excluded", validate(), flush=True)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(window, range(WINDOWS)))
