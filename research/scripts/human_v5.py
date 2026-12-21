"""Test human move difficulty, lure uptake and follow-through on fresh decisions."""

from __future__ import annotations

import argparse
import json
import math

import chess
import chess.engine
import numpy as np
import polars as pl
from lookahead_probe import win_probability
from sample_v5 import ROOT

from swindlefish.engines.maia import MaiaPool, nearest_maia_rating


def lines(engine, b, depth):
    moves = engine.analyse(
        b.copy(stack=False),
        chess.engine.Limit(depth=depth),
        multipv=b.legal_moves.count(),
        game=object(),
    )
    cp = {row["pv"][0]: row["score"].relative.score(mate_score=10000) for row in moves}
    if set(cp) != set(b.legal_moves):
        raise ValueError(b.fen())
    return cp


def measure(engine, pool, row, depth, deep):
    board = chess.Board(row["fen"])
    policy = pool.policy(board, nearest_maia_rating(int(row["stm_rating"])))
    cp = lines(engine, board, depth)
    if set(cp) != set(policy):
        raise ValueError("Policy coverage")
    prob = np.array([policy[m] for m in cp])
    value = win_probability(np.array(list(cp.values())))
    drop = value.max() - value
    safe = drop <= 0.05
    played = board.parse_uci(row["played"])
    j = list(cp).index(played)
    # Pick a lure before looking at which reply the player chose.
    tempting = [i for i in range(len(cp)) if drop[i] >= 0.15 and prob[i] >= 0.05]
    lure = max(tempting, key=lambda i: prob[i] * drop[i], default=None)
    taken = lure is not None and lure == j
    punished = None
    if taken and row["reply"]:
        board.push(played)
        reply = lines(engine, board, depth)
        values = win_probability(np.array(list(reply.values())))
        punished = bool(
            max(values) - values[list(reply).index(board.parse_uci(row["reply"]))] <= 0.05
        )
        board.pop()
    result = {
        "site": row["site"],
        "ply_index": row["ply_index"],
        "mass": float(prob[safe].sum()),
        "uniform": float(safe.mean()),
        "severity": float(prob @ drop),
        "entropy": -sum(p * math.log(p) for p in prob if p > 0),
        "log_k": math.log(int(safe.sum())),
        "mistake": int(not safe[j]),
        "bait": lure is not None,
        "taken": taken,
        "punished": punished,
        "deeper_flip": None,
        "unstable": None,
    }
    if deep:
        # Spend extra search only on an independently sampled diagnostic subset.
        first = lines(engine, board, 4)
        last = lines(engine, board, 10)
        result["unstable"] = max(first, key=first.get) != max(cp, key=cp.get)
        result["deeper_flip"] = max(last, key=last.get) != max(cp, key=cp.get)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--depth", type=int, default=7)
    p.add_argument("--engine", default="data/v5/Stockfish-sf_16/src/stockfish")
    args = p.parse_args()
    with chess.engine.SimpleEngine.popen_uci(args.engine) as engine, MaiaPool() as pool:
        engine.configure({"Threads": 1, "Hash": 2})
        for month in ["2026-04", "2026-07", "2026-11"]:
            path = ROOT / f"human-d{args.depth}-{month}.jsonl"
            f = (
                pl.read_parquet(ROOT / f"d8-single-h2-n150-{month}.parquet")
                .filter(~pl.col("flagged") & (pl.col("stm_legal_moves") > 1))
                .gather_every(6)
            )
            previous = (
                [json.loads(line) for line in path.read_text().splitlines()]
                if path.exists()
                else []
            )
            with path.open("a") as out:
                for i, row in enumerate(f.iter_rows(named=True)):
                    if i < len(previous):
                        if (previous[i]["site"], previous[i]["ply_index"]) != (
                            row["site"],
                            row["ply_index"],
                        ):
                            raise ValueError("Cache mismatch")
                        continue
                    metrics = measure(engine, pool, row, args.depth, i % 15 == 0)
                    print(json.dumps(metrics), file=out, flush=True)
            print(month, len(f), flush=True)


if __name__ == "__main__":
    main()
