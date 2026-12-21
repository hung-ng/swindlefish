"""Measure human decisions before the move and label them with separate searches."""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from concurrent.futures import ProcessPoolExecutor

import chess
import polars as pl
from rows_v6 import Search, parse
from sample_v6 import CAL, ROOT, TEST, TRAIN, WINDOWS, key, read

from swindlefish.engines.maia import MaiaPool, nearest_maia_rating

SOURCE = ROOT / "mistakes"
LINE = re.compile(r" multipv (\d+) score (mate|cp) (-?\d+).*? pv (\S+)")
SPLITS = {
    "train": (TRAIN, 240),
    "cal": ([CAL], 320),
    "test": ([TEST], 400),
    "cal12": ([CAL], 60),
    "test12": ([TEST], 100),
    "chess": (["chess"], 60),
    "chess12": (["chess"], 30),
    "chess_mixed": (["mixed"], 60),
    "chess_mixed12": (["mixed"], 30),
}


def positions(month, index, count):
    if month in ("chess", "mixed"):
        f = pl.read_parquet("data/v5/d12-single-h16-n100-fresh.parquet").filter(
            ~pl.col("flagged") & (pl.col("stm_legal_moves") > 1)
        )
        if month == "mixed":
            # Keep the same ordering of games as the early-position transfer check.
            f = (
                f.with_row_index()
                .with_columns(
                    pl.Series(
                        "shuffle",
                        [
                            key(f"risk:{site}:{ply}")
                            for site, ply in f.select("site", "ply").iter_rows()
                        ],
                    )
                )
                .with_columns(pl.col("index").min().over("site").alias("game"))
            )
            f = f.sort("game", "shuffle")
        f = f.unique(subset="site", maintain_order=True, keep="first")
        yield from (
            f[index::8]
            .head(count)
            .select(
                "site",
                "fen",
                "stm_clock",
                "opp_clock",
                "increment",
                "base_seconds",
                "stm_rating",
                "opp_rating",
                "ply",
                "played",
            )
            .iter_rows(named=True)
        )
        return
    used = 0
    for raw in read(ROOT / "windows" / f"{month}-{index}.zst"):
        g = parse(raw)
        if not g:
            continue
        ply = 1 + int.from_bytes(key("risk:" + g["site"])[:8], "big") % (len(g["moves"]) - 1)
        board = chess.Board()
        for san in g["moves"][:ply]:
            board.push_san(san)
        if board.legal_moves.count() <= 1:
            continue
        white = board.turn
        yield dict(
            site=g["site"],
            fen=board.fen(),
            ply=ply,
            played=board.parse_san(g["moves"][ply]).uci(),
            stm_clock=g["clock"][ply - 2] if ply > 1 else g["base_seconds"],
            opp_clock=g["clock"][ply - 1],
            base_seconds=g["base_seconds"],
            increment=g["increment"],
            stm_rating=g["white_elo" if white else "black_elo"],
            opp_rating=g["black_elo" if white else "white_elo"],
        )
        used += 1
        if used == count:
            return
    raise ValueError("Too few games")


def scalar(kind, score):
    n = int(score)
    return n if kind == "cp" else (10000 if n > 0 else -10000)


def candidates(engine, fen, depth):
    engine.send(f"ucinewgame\nposition fen {fen}\ngo depth {depth}")
    best = {}
    for line in engine.read_until("bestmove"):
        if line.startswith("bestmove"):
            rows = [best[i] for i in sorted(best)]
            if not rows or len({m for m, _ in rows}) != len(rows):
                raise ValueError((fen, rows))
            return rows
        if line.startswith(f"info depth {depth} ") and (match := LINE.search(line)):
            best[int(match[1])] = (match[4], scalar(match[2], match[3]))
    raise RuntimeError("Stockfish stopped")


def label(search, fen, played, depth):
    # No history or transposition table is shared with the feature search.
    b = chess.Board(fen)
    before = scalar(*search.evaluate(fen, depth))
    b.push_uci(played)
    if b.is_checkmate():
        after = 10000
    elif b.is_game_over():
        after = 0
    else:
        after = -scalar(*search.evaluate(b.fen(), depth))
    return [before, after]


def chunk(args):
    split, month, index, count = args
    path = SOURCE / f"{split}-{month}-{index}.jsonl"
    if path.exists():
        return
    temp = path.with_suffix(f".{os.getpid()}.partial")
    start = time.monotonic()
    depth = 12 if split.endswith("12") else 7
    with (
        Search(16 if depth == 12 else 1) as sf,
        Search(2) as judge,
        MaiaPool() as pool,
        temp.open("w") as sink,
    ):
        sf.send("setoption name MultiPV value 20")
        done = 0
        for r in positions(month, index, count):
            b = chess.Board(r["fen"])
            moves = candidates(sf, r["fen"], depth)
            policy = pool.policy(b, nearest_maia_rating(int(r["stm_rating"])))
            if set(policy) != set(b.legal_moves) or len(moves) != min(len(policy), 20):
                raise ValueError((r["fen"], len(policy), len(moves)))
            prob = [policy[b.parse_uci(m)] for m, _ in moves]
            target = label(judge, r["fen"], r["played"], 10)
            deeper = label(judge, r["fen"], r["played"], 12) if depth == 12 else None
            print(
                json.dumps(r | dict(moves=moves, maia=prob, target=target, deeper=deeper)),
                file=sink,
            )
            done += 1
    if done != count:
        raise ValueError((path, count, done))
    temp.replace(path)
    print(path, done, f"{time.monotonic() - start:.1f}s", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sets", nargs="+", choices=list(SPLITS))
    p.add_argument("--workers", type=int, default=2)
    args = p.parse_args()
    SOURCE.mkdir(exist_ok=True)
    tasks = [
        (s, m, i, SPLITS[s][1]) for s in args.sets for m in SPLITS[s][0] for i in range(WINDOWS)
    ]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(chunk, tasks))


if __name__ == "__main__":
    main()
