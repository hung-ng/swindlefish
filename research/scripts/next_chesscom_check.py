"""Verify the retained Chess.com inputs against PGNs and a second UCI client."""

import json

import chess.engine
import numpy as np
import polars as pl
from next_chesscom_search import ROOT, manifest, parts, raw_games, roster, verify
from rows_v6 import ENGINE, parse
from score_chesscom import analyse_position, normalise_pgn

from swindlefish.winprob.history import MATE_CP


def verify_game(item, g):
    pgn = normalise_pgn(item["pgn"])
    raw = parse(pgn) if pgn else None
    if raw is None or any(raw[k] != g[k] for k in ("white_score", "base_seconds", "increment")):
        raise ValueError("Different game headers or outcome")
    board = chess.Board()
    for san, uci in zip(raw["moves"], g["moves"], strict=True):
        if board.push_san(san).uci() != uci:
            raise ValueError("Different moves")
    np.testing.assert_allclose(raw["clock"], g["clock"], rtol=1e-6, atol=1e-6)


def verify_positions(engine, path):
    f = pl.read_parquet(path)
    for j in [0, len(f) // 2]:
        r = f.row(j, named=True)
        b = chess.Board(r["fen"])
        cp, mate = analyse_position(engine, b)
        sign = 1 if b.turn else -1
        if mate is None:
            if r["is_mate"] or cp * sign != r["eval_scalar"]:
                raise ValueError("Different classical evaluation")
        elif (
            not r["is_mate"]
            or abs(mate) != r["mate_moves"]
            or np.sign(mate) * sign * MATE_CP != r["eval_scalar"]
        ):
            raise ValueError("Different mate evaluation")


def run():
    games = roster()
    if manifest(games) != json.loads((ROOT / "manifest.json").read_text()):
        raise ValueError("Different sample or engine")
    lookup = {g["site"]: g for g in games}
    for site, item in raw_games():
        if site in lookup:
            verify_game(item, lookup.pop(site))
    if lookup:
        raise ValueError("Missing PGN")
    print(len(games), "raw game inputs matched", flush=True)
    checked = 0
    with chess.engine.SimpleEngine.popen_uci(str(ENGINE)) as sf:
        sf.configure({"Use NNUE": False, "Hash": 16, "Threads": 1})
        for path, batch in parts(games):
            verify(path, batch)
            verify_positions(sf, path)
            checked += 2
    print(checked, "searches matched")


if __name__ == "__main__":
    run()
