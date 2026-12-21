"""Take independent time windows from the public standard rated archives."""

from __future__ import annotations

import hashlib
from itertools import islice
from pathlib import Path

import zstandard as zstd
from extract_games import MONTH_SOURCE_TEMPLATE

from swindlefish.data.extract import ineligible_reason, parse_headers
from swindlefish.data.games import parse_time_control
from swindlefish.data.windows import open_windows

ROOT = Path("data/v6")
TRAIN = [f"2026-{m:02}" for m in range(1, 9)]
CAL = "2026-09"
TEST = "2026-10"
WINDOWS = 8
PHASE = 0.6727
COUNT = 4000


def key(text):
    return hashlib.sha256(("swindlefish-v6:" + text).encode()).digest()


def choose(games):
    for game in sorted(
        games, key=lambda s: key(parse_headers(s.partition("\n\n")[0]).get("Site", ""))
    ):
        head, _, moves = game.partition("\n\n")
        h = parse_headers(head)
        if ineligible_reason(h) or "FEN" in h or h.get("SetUp") == "1":
            continue
        if not parse_time_control(h.get("TimeControl", "")) or moves.count("[%clk") < 2:
            continue
        yield game


def archive(month):
    folder = ROOT / "windows"
    folder.mkdir(parents=True, exist_ok=True)
    if all((folder / f"{month}-{i}.zst").exists() for i in range(WINDOWS)):
        return
    for w in open_windows(
        MONTH_SOURCE_TEMPLATE.format(month=month),
        n_windows=WINDOWS,
        workers=3,
        phase=PHASE,
        frames=1,
        fetch_bytes=10_000_000,
    ):
        out = folder / f"{month}-{w.index}.zst"
        if out.exists():
            continue

        picks = list(islice(choose(w.games), COUNT + 250))
        if len(picks) < COUNT:
            raise ValueError((out, len(picks)))
        tmp = out.with_suffix(".partial")
        tmp.write_bytes(zstd.ZstdCompressor(level=2).compress("\0".join(picks).encode()))
        tmp.replace(out)
        print(out, len(w.games), len(picks), flush=True)


def read(path):
    return zstd.ZstdDecompressor().decompress(path.read_bytes()).decode().split("\0")


if __name__ == "__main__":
    for month in [*TRAIN, CAL, TEST]:
        archive(month)
