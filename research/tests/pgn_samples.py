"""Synthetic Lichess games and archives for extraction and replay tests."""

import re
import struct
from pathlib import Path

import zstandard as zstd

from swindlefish.data.windows import SKIPPABLE_MAGIC


def annotated_game(site_id: str) -> str:
    return f"""[Event "Rated Blitz game"]
[Site "https://lichess.org/{site_id}"]
[Result "0-1"]
[WhiteElo "2259"]
[BlackElo "2257"]
[TimeControl "180+2"]
[Termination "Normal"]

1. d4 {{ [%eval 0.17] [%clk 0:03:00] }} 1... d5 {{ [%eval 0.24] [%clk 0:02:58] }} \
2. Nc3 {{ [%eval -0.07] [%clk 0:02:55] }} 2... Nf6 {{ [%eval 0.0] [%clk 0:02:50] }} 0-1"""


def without_evals(game: str) -> str:
    return re.sub(r"\[%eval [^\]]+\] ", "", game)


def write_archive(path: Path, games: list[str]) -> str:
    path.write_bytes(zstd.ZstdCompressor().compress("\n\n".join(games).encode()))
    return str(path)


def pzstd(text: bytes, chunk: int, *, checksum: bool) -> tuple[bytes, list[int], list[int]]:
    """Archive `text` in pzstd layout. Returns the bytes, each frame header's byte
    offset in the archive, and each frame's starting offset in `text`."""
    compressor = zstd.ZstdCompressor(write_content_size=False, write_checksum=checksum)
    out = bytearray()
    headers, text_starts = [], []
    for start in range(0, len(text), chunk):
        frame = compressor.compress(text[start : start + chunk])
        headers.append(len(out))
        text_starts.append(start)
        out += struct.pack("<III", SKIPPABLE_MAGIC, 4, len(frame)) + frame
    return bytes(out), headers, text_starts
