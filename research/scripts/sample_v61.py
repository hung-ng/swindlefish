"""Second training sample and a separate November panel, selected without analysis tags."""

from __future__ import annotations

from itertools import islice
from pathlib import Path

import zstandard as zstd
from sample_v6 import COUNT, MONTH_SOURCE_TEMPLATE, TRAIN, WINDOWS, choose

from swindlefish.data.windows import open_windows

ROOT = Path("data/v61")
MONTH = "2026-11"
PHASE = 0.19837


def collect(month):
    if month not in (*TRAIN, MONTH):
        raise ValueError("Outside study period")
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
        path = folder / f"{month}-{w.index}.zst"
        if path.exists():
            continue
        raw = list(islice(choose(w.games), COUNT + 250))
        if len(raw) < COUNT:
            raise ValueError("Incomplete archive window")
        tmp = path.with_suffix(".partial")
        tmp.write_bytes(zstd.ZstdCompressor(level=2).compress("\0".join(raw).encode()))
        tmp.replace(path)
        print(path, len(raw), flush=True)


if __name__ == "__main__":
    for month in [MONTH, *TRAIN]:
        collect(month)
