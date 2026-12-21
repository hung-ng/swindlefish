"""Repeat mistake learning with the exact evaluator used in the app."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ProcessPoolExecutor

import chess
from fit_mistake import SOURCE, build, records
from mistake_rows import SPLITS, candidates
from rows_v6 import Search
from sample_v6 import ROOT, WINDOWS

from swindlefish.engines.maia import MaiaPool, nearest_maia_rating

FOLDER = ROOT / "classical"


def chunk(name):
    src = SOURCE / name
    dest = FOLDER / name
    if dest.exists():
        return
    depth = 12 if name.split("-")[0].endswith("12") else 7
    tmp = dest.with_suffix(".partial")
    with Search(16 if depth == 12 else 1) as engine, MaiaPool() as pool, tmp.open("w") as sink:
        engine.send("setoption name Use NNUE value false\nsetoption name MultiPV value 20")
        for line in src.read_text().splitlines():
            row = json.loads(line)
            b = chess.Board(row["fen"])
            moves = candidates(engine, row["fen"], depth)
            probs = pool.policy(b, nearest_maia_rating(int(row["stm_rating"])))
            if set(probs) != set(b.legal_moves) or len(moves) != min(20, len(probs)):
                raise ValueError("Missing moves")
            new = row | dict(moves=moves, maia=[probs[b.parse_uci(m)] for m, _ in moves])
            print(json.dumps(new), file=sink)
    tmp.replace(dest)
    print(dest, flush=True)


def files(split):
    return [
        f"{split}-{month}-{index}.jsonl" for month in SPLITS[split][0] for index in range(WINDOWS)
    ]


def prepare(split):
    if split == "test12":
        # Read the exact candidate lists produced by the npm WASM build.
        raw = [
            json.loads(line)
            for i in range(WINDOWS)
            for line in (ROOT / f"wasm-{i}.jsonl").read_text().splitlines()
        ]
        source = []
        for r, x in zip(records(split), raw, strict=True):
            if r["site"] != x["site"] or r["fen"] != x["fen"]:
                raise ValueError("Game mismatch")
            source.append(r | x | dict(maia=[0.0] * len(x["moves"])))
    else:
        source = [
            json.loads(line)
            for name in files(split)
            for line in (FOLDER / name).read_text().splitlines()
        ]
        for a, b in zip(source, records(split), strict=True):
            if any(a[k] != b[k] for k in ("site", "fen", "played", "target")):
                raise ValueError("Different examples")
    return build(source)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    FOLDER.mkdir(exist_ok=True)
    names = [file for s in ["train", "cal12", "chess_mixed12"] for file in files(s)]
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(chunk, names))


if __name__ == "__main__":
    main()
