"""Read opening prefixes from the October and November rated archives."""

import argparse
import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import polars as pl
from extract_games import MONTH_SOURCE_TEMPLATE
from replay_v62 import strip_names
from rows_v6 import parse
from score_replay_v62 import digest

from swindlefish.data.extract import ineligible_reason, parse_headers
from swindlefish.data.windows import http_fetcher, read_window, remote_size, window_offsets

ROOT = Path("data/openings")
# Independent runs check their own selection and keep reports under data/.
REPLICATION = os.environ.get("SWINDLEFISH_OPENING_REPLICATION") == "1"
REPORTS = ROOT if REPLICATION else Path("docs")
# Month, destination, window count, phase, complete frames, maximum half-moves.
SAMPLES = {
    "october": ("2026-10", ROOT / "october-windows", 48, 0.40937, 4, 6),
    "november": ("2026-11", ROOT / "windows", 24, 0.69513, 2, 7),
    "confirm": ("2026-11", ROOT / "confirm-windows", 16, 0.31751, 2, 7),
    "holdout": ("2026-11", ROOT / "holdout-windows", 32, 0.10, 2, 7),
    "return": ("2026-11", ROOT / "return-windows", 32, 0.43, 1, 24),
    "complete": ("2026-11", ROOT / "complete-windows", 32, 0.78, 1, 6),
    "short": ("2026-11", ROOT / "short-windows", 32, 0.18, 2, 6),
    "tactics": ("2026-11", ROOT / "tactics-windows", 32, 0.51, 2, 6),
}
CONTROLS = {"60+0", "180+0", "180+2", "300+0", "600+0"}
FULL_GAMES = {"complete", "short", "tactics"}


def identity(text):
    # Match the earlier clock sample. Combine the site hash with both player hashes
    # for game identity since two sites can differ only by case.
    return hashlib.blake2b(text.lower().encode(), digest_size=12).hexdigest()


def extract(text, month, limit, *, sample=None):
    complete = sample in FULL_GAMES
    head = text.partition("\n\n")[0]
    h = parse_headers(head)
    if h.get("TimeControl") not in CONTROLS or ineligible_reason(h):
        return None
    if complete and h["TimeControl"] != "180+0":
        return None
    if (
        "FEN" in h
        or h.get("SetUp") == "1"
        or any(h.get(s + "Berserk") == "true" for s in ("White", "Black"))
    ):
        return None
    if not h["UTCDate"].replace(".", "-").startswith(month):
        raise ValueError("Unexpected archive month")
    game = parse(text)
    if not game or len(game["moves"]) < 3:
        return None
    site = identity(h["Site"])
    extra = ()
    if complete:
        clock = game["clock"]
        if clock[:2] != [180, 180] or any(t > clock[i] for i, t in enumerate(clock[2:])):
            return None
        keep = (
            sample == "tactics"
            or (sample == "short" and len(clock) <= 40)
            or (sample == "complete" and site[3] in "01")
        )
        pgn = strip_names(text, int(site[:6], 16)) if keep else None
        extra = (len(clock) - 1, pgn)
        if sample == "tactics":
            extra += (" ".join(game["moves"][:7]),)
    end = min(limit, len(game["moves"]) - int(sample == "return" or complete))
    clocks = game["clock"][:end]
    return (
        site,
        identity(h["White"]),
        identity(h["Black"]),
        game["white_elo"],
        game["black_elo"],
        game["base_seconds"],
        game["increment"],
        int(2 * game["white_score"] - 1),
        game["termination"] == "Time forfeit",
        game["tagged"],
        " ".join(game["moves"][:end]),
        *map(int, clocks),
        *([None] * (limit - len(clocks))),
        *extra,
    )


def paths(sample):
    month, folder, count, *_ = SAMPLES[sample]
    return [folder / f"{month}-{i:02}.parquet" for i in range(count)]


def validate(sample, i, path):
    month, _, count, phase, frames, _ = SAMPLES[sample]
    meta = json.loads(path.with_suffix(".json").read_text())
    if (
        meta["month"] != month
        or meta["index"] != i
        or meta["frames"] != frames
        or meta["offset"] != window_offsets(meta["size"], count, phase)[i]
        or meta["digest"] != digest(path)
    ):
        raise ValueError(f"Inconsistent archive sample at {path}")
    return meta


def collect(sample):
    month, folder, count, phase, frames, limit = SAMPLES[sample]
    folder.mkdir(exist_ok=True, parents=True)
    files = paths(sample)
    for i, path in enumerate(files):
        if path.exists():
            validate(sample, i, path)
    missing = [i for i, p in enumerate(files) if not p.exists()]
    if not missing:
        return
    url = MONTH_SOURCE_TEMPLATE.format(month=month)
    size = remote_size(url)
    fetch = http_fetcher(url)
    offsets = window_offsets(size, count, phase)

    def get(i):
        w = read_window(
            fetch, offsets[i], index=i, frames=frames, fetch_bytes=(frames + 1) * 5_000_000
        )
        if w.frames != frames:
            raise ValueError("Incomplete archive window")
        rows = [r for g in w.games if (r := extract(g, month, limit, sample=sample))]
        columns = [
            "id",
            "white",
            "black",
            "wr",
            "br",
            "base",
            "inc",
            "result",
            "timeout",
            "tagged",
            "line",
        ]
        columns.extend(f"c{n + 1}" for n in range(limit))
        if sample in FULL_GAMES:
            columns.extend(["live", "pgn"])
        if sample == "tactics":
            columns.append("played")
        table = pl.DataFrame(rows, schema=columns, orient="row", infer_schema_length=None)
        path = files[i]
        tmp = path.with_suffix(".partial")
        table.write_parquet(tmp)
        meta = dict(
            index=i,
            month=month,
            size=size,
            frames=frames,
            offset=w.offset,
            header=w.header_offset,
            counts=dict(total=len(w.games), kept=len(rows)),
            digest=digest(tmp),
        )
        path.with_suffix(".json").write_text(json.dumps(meta))
        tmp.replace(path)
        print(path, len(table), flush=True)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(get, missing))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sample", choices=SAMPLES)
    collect(parser.parse_args().sample)
