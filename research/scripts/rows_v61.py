"""Fresh classical searches, with paired four-ply and eight-ply training panels."""

from __future__ import annotations

import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor

import polars as pl
from rows_v6 import Search, parse, replay
from rows_v6 import process as original
from sample_v6 import CAL, COUNT, TEST, TRAIN, WINDOWS, key, read
from sample_v6 import ROOT as V6
from sample_v61 import MONTH, ROOT
from v5_rows import flag_turn

from swindlefish.winprob.v5 import enrich
from swindlefish.winprob.v6 import BOARD

BASE = V6 / "d6-k2-n4000-classical"
EXTRA = ROOT / "additional"
PANELS = {
    "expand": (EXTRA, TRAIN, COUNT, 6),
    "calibrate": (ROOT / "calibrate", [CAL], 100, 12),
    "classical": (ROOT / "classical", [MONTH], 200, 12),
    "nnue": (ROOT / "deep-nnue", [MONTH], 100, 12),
    "broad": (ROOT / "broad", [MONTH], 500, 6),
}


def block(site, n):
    start = int.from_bytes(key(site)[:8], "big") % (n - 1)
    return sorted(1 + (start + i) % (n - 1) for i in range(min(4, n - 1)))


def generate(task):
    study, month, index = task
    if study == "october":
        return original((TEST, index, 6, 100, 10, "classical"))
    if study == "base":
        return original((month, index, 6, COUNT, 2, "classical"))
    folder, _, limit, depth = PANELS[study]
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / f"{month}-{index}.parquet"
    roster = path.with_suffix(".games.parquet")
    if path.exists() and roster.exists():
        return
    raw = read((V6 if month == CAL else ROOT) / "windows" / f"{month}-{index}.zst")
    start = time.monotonic()
    games = []
    rows = []
    with Search(16 if depth >= 10 else 1) as engine:
        if study != "nnue":
            engine.send("setoption name Use NNUE value false")
        for text in raw:
            game = parse(text)
            if game is None:
                continue
            selected = block(game["site"], len(game["moves"])) if study == "expand" else None
            rows.extend(replay(game, engine, depth, 2 if selected else 10, selected=selected))
            games.append(
                {k: v for k, v in game.items() if k not in ("moves", "white_title", "black_title")}
                | dict(flagged=flag_turn(game))
            )
            if len(games) == limit:
                break
    if len(games) != limit:
        raise ValueError("Incomplete sample")
    frame = enrich(pl.DataFrame(rows, infer_schema_length=None))
    if study == "expand":
        frame = frame.select(*BOARD, "site", "flagged", "result", "ply_index", "tagged")
    for dest, table in [(roster, pl.DataFrame(games, infer_schema_length=None)), (path, frame)]:
        tmp = dest.with_suffix(f".{os.getpid()}.partial")
        table.write_parquet(tmp)
        tmp.replace(dest)
    print(path, len(games), len(rows), round(time.monotonic() - start, 1), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", nargs="+", choices=["base", "october", *PANELS])
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--first", type=int, default=0)
    p.add_argument("--last", type=int, default=WINDOWS)
    args = p.parse_args()
    jobs = [
        (s, m, i)
        for s in args.study
        for m in ([*TRAIN, CAL] if s == "base" else [TEST] if s == "october" else PANELS[s][1])
        for i in range(args.first, args.last)
    ]
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(generate, jobs))
