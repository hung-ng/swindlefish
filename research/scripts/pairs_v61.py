"""Forecast the difficulty of a move and of the reply to Stockfish's first choice."""

from __future__ import annotations

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack

import chess
from mistake_rows import candidates, label
from rows_v6 import Search, parse, plies
from sample_v6 import CAL, TEST, WINDOWS, key, read
from sample_v6 import ROOT as V6
from sample_v61 import MONTH, ROOT
from wasm_v6 import Wasm

from swindlefish.engines.maia import MaiaPool, nearest_maia_rating

FOLDER = ROOT / "pairs"
SETS = {
    "train": (CAL, 600, 300),
    "check": (TEST, 0, 100),
    "test": (MONTH, 0, 150),
    "browser": (MONTH, 0, 80),
}


def examples(month, index, start, count):
    raw = read((ROOT if month == MONTH else V6) / "windows" / f"{month}-{index}.zst")
    used = 0
    for text in raw:
        g = parse(text)
        if g is None:
            continue
        used += 1
        if used <= start:
            continue
        if used > start + count:
            return
        board = chess.Board()
        site = g["site"]
        choices = []
        picks = plies(site, len(g["moves"]))
        for i, san in enumerate(g["moves"]):
            if i in picks and board.legal_moves.count() > 1:
                choices.append((i, board.fen(), board.turn))
            if i == picks[-1]:
                break
            board.push_san(san)
        if not choices:
            continue
        ply, fen, white = min(choices, key=lambda p: key(f"pair:{site}:{p[0]}"))
        yield (
            dict(
                site=site,
                fen=fen,
                ply=ply,
                stm_rating=g["white_elo" if white else "black_elo"],
                opp_rating=g["black_elo" if white else "white_elo"],
                base_seconds=g["base_seconds"],
                increment=g["increment"],
                stm_clock=g["clock"][ply - 2] if ply > 1 else g["base_seconds"],
                opp_clock=g["clock"][ply - 1],
            ),
            g["moves"][ply],
        )


def continuation(row, move):
    b = chess.Board(row["fen"])
    b.push_uci(move)
    if b.is_game_over() or b.legal_moves.count() < 2:
        return None
    # Assume an immediate move and apply the increment without ever reading the actual time spent.
    return dict(
        fen=b.fen(),
        ply=row["ply"] + 1,
        stm_rating=row["opp_rating"],
        opp_rating=row["stm_rating"],
        stm_clock=row["opp_clock"],
        opp_clock=row["stm_clock"] + row["increment"],
        base_seconds=row["base_seconds"],
        increment=row["increment"],
    )


def enrich(row, engine, pool, depth):
    b = chess.Board(row["fen"])
    moves = candidates(engine, row["fen"], depth)
    prob = pool.policy(b, nearest_maia_rating(int(row["stm_rating"])))
    if len(moves) != min(20, b.legal_moves.count()) or set(prob) != set(b.legal_moves):
        raise ValueError("Incomplete search")
    return dict(row, moves=moves, maia=[prob[b.parse_uci(m)] for m, _ in moves])


def collect(task):
    name, i = task
    path = FOLDER / f"{name}-{i}.jsonl"
    if path.exists():
        return
    tmp = path.with_suffix(f".{os.getpid()}.partial")
    deep = name == "browser"
    with ExitStack() as stack:
        sf = stack.enter_context(Search(16))
        sf.send("setoption name MultiPV value 20\nsetoption name Use NNUE value false")
        pool = stack.enter_context(MaiaPool())
        first = stack.enter_context(Wasm()) if deep else sf
        judge = stack.enter_context(Search(2)) if deep else None
        sink = stack.enter_context(tmp.open("w"))
        month, start, count = SETS[name]
        n = 0
        for row, san in examples(month, i, start, count):
            current = enrich(row, first, pool, 12 if deep else 7)
            after = continuation(row, current["moves"][0][0])
            reply = enrich(after, sf, pool, 7) if after else None
            played = chess.Board(row["fen"]).parse_san(san).uci()
            target = label(judge, row["fen"], played, 10) if deep else None
            print(
                json.dumps(current | dict(reply=reply, played=played, target=target, deeper=None)),
                file=sink,
            )
            n += 1
        if n < count * 0.95:
            raise ValueError("Too few usable decisions")
    tmp.replace(path)
    print(path, n, flush=True)


def records(name):
    return [
        json.loads(x)
        for i in range(WINDOWS)
        for x in (FOLDER / f"{name}-{i}.jsonl").read_text().splitlines()
    ]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sets", nargs="+", choices=list(SETS))
    p.add_argument("--workers", type=int, default=1)
    args = p.parse_args()
    FOLDER.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.workers) as pool:
        list(pool.map(collect, [(s, i) for s in args.sets for i in range(WINDOWS)]))
    if "browser" in args.sets:
        with (FOLDER / "holdout.jsonl").open("w") as sink:
            for record in records("browser"):
                del record["reply"]
                print(json.dumps(record), file=sink)
