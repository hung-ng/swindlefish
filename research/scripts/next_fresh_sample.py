"""Collect a separate November sample for the clock follow-up."""

import json
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import polars as pl
import zstandard as zstd
from clock_v62 import low_plies
from next_chesscom_search import digest
from rows_v6 import ENGINE, Search, parse, replay
from sample_v6 import MONTH_SOURCE_TEMPLATE, WINDOWS, choose, key, read
from sample_v61 import MONTH
from sample_v61 import ROOT as PREVIOUS

from swindlefish.data.extract import parse_headers
from swindlefish.data.windows import open_windows
from swindlefish.winprob.v5 import enrich

ROOT = Path("data/next/fresh")
PHASE = 0.41653
COUNT = 2000
GENERAL = 250


def eligible(text):
    h = parse_headers(text.partition("\n\n")[0])
    if not h.get("UTCDate", "").startswith(MONTH.replace("-", ".") + "."):
        return None
    g = parse(text)
    if g and all(t == g["base_seconds"] for t in g["starts"]):
        return g


def fetch():
    ROOT.mkdir(parents=True, exist_ok=True)
    if all((ROOT / f"{i}.zst").exists() for i in range(WINDOWS)):
        return
    for w in open_windows(
        MONTH_SOURCE_TEMPLATE.format(month=MONTH),
        n_windows=WINDOWS,
        workers=2,
        phase=PHASE,
        frames=1,
        fetch_bytes=10_000_000,
    ):
        path = ROOT / f"{w.index}.zst"
        raw = []
        for game in choose(w.games):
            if eligible(game):
                raw.append(game)
            if len(raw) == COUNT:
                break
        if len(raw) != COUNT:
            raise ValueError("Incomplete window")
        data = zstd.ZstdCompressor(level=2).compress("\0".join(raw).encode())
        tmp = path.with_suffix(".partial")
        tmp.write_bytes(data)
        tmp.replace(path)
        print(path, len(raw), flush=True)


def prior_ids():
    ids = set()
    for i in range(WINDOWS):
        older = Path("data/v5/raw") / f"{MONTH}-{i}.jsonl"
        ids.update(json.loads(line)["site"] for line in older.read_text().splitlines())
        for text in read(PREVIOUS / "windows" / f"{MONTH}-{i}.zst"):
            ids.add(parse_headers(text.partition("\n\n")[0])["Site"])
    return ids


def validate():
    seen = prior_ids()
    n = len(seen)
    for i in range(WINDOWS):
        games = read(ROOT / f"{i}.zst")
        if len(games) != COUNT:
            raise ValueError("Different roster")
        for text in games:
            g = eligible(text)
            if not g or g["site"] in seen:
                raise ValueError("Ineligible or previously seen game")
            seen.add(g["site"])
    return n


def select(g, index):
    n = len(g["moves"])
    low = set(low_plies(g))
    pick = None
    if index < GENERAL:
        pick = 1 + int.from_bytes(key("fresh:" + g["site"])[:8], "big") % (n - 1)
    turns = sorted(low | ({pick} if pick is not None else set()))
    return turns, pick


def metadata(i):
    paths = [ROOT / f"{i}.zst", Path(__file__), ENGINE, Path("research/scripts/rows_v6.py")]
    return {str(path): digest(path) for path in paths}


def window(i):
    path = ROOT / f"{i}.parquet"
    stamp = path.with_suffix(".json")
    spec = metadata(i)
    if stamp.exists() and json.loads(stamp.read_text()) == dict(spec, rows=digest(path)):
        return
    rows = []
    with Search(16) as sf:
        sf.send("setoption name Use NNUE value false")
        sf.evaluate = lru_cache(12000)(sf.evaluate)
        for index, text in enumerate(read(ROOT / f"{i}.zst")):
            g = eligible(text)
            turns, pick = select(g, index)
            if not turns:
                continue
            n = len(g["moves"])
            if n not in turns:
                g["termination"] = "Normal"
            out = replay(g, sf, 12, 2, selected=[p for p in turns if p < n])
            if [row["ply_index"] for row in out] != turns:
                raise ValueError("Different turns")
            for row in out:
                rows.append(dict(**row, window=i, general=row["ply_index"] == pick))
    f = enrich(pl.DataFrame(rows, infer_schema_length=None))
    if f["general"].sum() != GENERAL or len(
        f.filter(~pl.col("general") & (pl.col("stm_clock") >= 3))
    ):
        raise ValueError("Wrong turn selection")
    f.write_parquet(path)
    stamp.write_text(json.dumps(dict(spec, rows=digest(path))))
    print(i, len(f), flush=True)


def load():
    prior = validate()
    frames = []
    for i in range(WINDOWS):
        path = ROOT / f"{i}.parquet"
        if json.loads(path.with_suffix(".json").read_text()) != dict(
            metadata(i), rows=digest(path)
        ):
            raise ValueError("Changed input")
        frames.append(pl.read_parquet(path))
    return prior, pl.concat(frames, how="vertical_relaxed")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fetch", "search"])
    if parser.parse_args().mode == "fetch":
        fetch()
    else:
        print("Prior games excluded", validate(), flush=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(window, range(WINDOWS)))
