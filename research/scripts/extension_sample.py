"""Make a game-disjoint November test panel for the rating and clock comparison."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from itertools import islice
from pathlib import Path

import polars as pl
import zstandard as zstd
from candidate_sample import (
    EARLIER,
    MONTH,
    WINDOWS,
    choose,
    digest,
    eligible,
    identity,
    prior_ids,
    read,
)
from candidate_sample import ROOT as CANDIDATE
from clock_v62 import low_plies
from rows_v6 import ENGINE, Search, replay
from sample_v6 import MONTH_SOURCE_TEMPLATE

from swindlefish.data.windows import open_windows
from swindlefish.winprob.v5 import enrich

ROOT = Path("data/extension/clocks")
PHASE = 0.052941
COUNT = 2000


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
            raise ValueError("Incomplete sample")
        data = zstd.ZstdCompressor(level=2).compress("\0".join(games).encode())
        if path.exists() and read(path) != games:
            raise ValueError("Archive changed")
        path.write_bytes(data)
        print(path, len(games), flush=True)


def roster():
    seen = {identity(site) for site in prior_ids()}
    earlier, players = set(), {}
    for folder in (EARLIER, CANDIDATE, ROOT):
        for i in range(WINDOWS):
            games = read(folder / f"{i}.zst")
            if folder == ROOT and len(games) != COUNT:
                raise ValueError("Missing test games")
            for text in games:
                g = eligible(text)
                uid = identity(g["site"])
                if uid in seen:
                    raise ValueError("Duplicate or previously seen game")
                seen.add(uid)
                pair = g["white_id"], g["black_id"]
                if folder == ROOT:
                    players[g["site"]] = pair
                else:
                    earlier.update(pair)
    return earlier, players, len(seen) - len(players)


def stamp(i):
    return dict(
        raw=digest(ROOT / f"{i}.zst"),
        engine=digest(ENGINE),
        scripts={
            name: digest(Path(__file__).with_name(name + ".py"))
            for name in (
                "extension_sample",
                "next_fresh_sample",
                "rows_v6",
                "clock_v62",
            )
        },
        panel=digest(ROOT / f"{i}.parquet"),
    )


def clock_panel(i, games):
    rows = []
    with Search(16) as sf:
        sf.send("setoption name Use NNUE value false")
        sf.evaluate = lru_cache(12000)(sf.evaluate)
        for g in games:
            if g["increment"] != 0 or not (turns := low_plies(g)):
                continue
            n = len(g["moves"])
            if n not in turns:
                g = g | {"termination": "Normal"}
            out = replay(g, sf, 12, 2, selected=[p for p in turns if p < n])
            if [r["ply_index"] for r in out] != turns:
                raise ValueError("Turn mismatch")
            rows.extend(dict(**r, window=i) for r in out)
    f = enrich(pl.DataFrame(rows, infer_schema_length=None))
    if not (f["stm_clock"] < 3).all():
        raise ValueError("Incorrect clock")
    return f


def window(i):
    meta = ROOT / f"{i}.json"
    if meta.exists():
        if json.loads(meta.read_text()) != stamp(i):
            raise ValueError("Stale clock rows")
        return
    f = clock_panel(i, map(eligible, read(ROOT / f"{i}.zst")))
    f.write_parquet(ROOT / f"{i}.parquet")
    meta.write_text(json.dumps(stamp(i)))
    print(i, len(f), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fetch", "search"])
    if parser.parse_args().mode == "fetch":
        fetch()
    else:
        print("Earlier IDs", roster()[2], flush=True)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(window, range(WINDOWS)))
