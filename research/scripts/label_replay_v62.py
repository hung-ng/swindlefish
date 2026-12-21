"""Check complete browser games and label human choices with a separate NNUE judge."""

from __future__ import annotations

import argparse
import hashlib
import json
import time

import chess
from mistake_rows import label
from replay_v62 import ROOT, sample
from rows_v6 import Search, parse

from swindlefish.engines.maia import MaiaPool, nearest_maia_rating


def read(path):
    return json.loads(path.read_text())


def checked(game, record):
    g = parse(game["pgn"])
    n = game["plies"]
    if (
        not g
        or len(g["moves"]) != n
        or g["white_score"] != game["result"]
        or g["tagged"] != game["tagged"]
        or record["id"] != game["id"]
        or len(record["rows"]) != n
        or len(record["candidates"]) != n + 1
    ):
        raise ValueError("Missing turns")
    starts = g["starts"]
    b = chess.Board()
    for i, moves in enumerate(record["candidates"]):
        own = b.turn == game["white"]
        width = 20 if own and i < n else 1
        legal = {m.uci() for m in b.legal_moves}
        choices = {m[0] for m in moves}
        if (
            len(choices) != len(moves)
            or len(choices) != min(width, len(legal))
            or not choices <= legal
        ):
            raise ValueError(f"Incorrect candidate list {game['id']} turn {i}")
        if i == n:
            break
        r = record["rows"][i]
        stm = g["clock"][i - 2] if i >= 2 else starts[i]
        opp = g["clock"][i - 1] if i else starts[1]
        if (
            r["stm"] != stm
            or r["opp"] != opp
            or r["ply"] != i + 1
            or r["own"] != own
            or r["white"] != b.turn
            or r["cp"] != max(m[1] for m in moves)
        ):
            raise ValueError("Forecast misaligned")
        move = b.parse_san(g["moves"][i])
        if i and own and len(moves) > 1:
            if "risk" not in r:
                raise ValueError("Missing review risk")
            yield dict(
                site=game["id"],
                ply=i,
                fen=b.fen(),
                stm_rating=g["white_elo" if b.turn else "black_elo"],
                opp_rating=g["black_elo" if b.turn else "white_elo"],
                stm_clock=stm,
                opp_clock=opp,
                base_seconds=g["base_seconds"],
                increment=g["increment"],
                moves=[[m[0], m[1]] for m in moves],
                played=move.uci(),
                risk=r["risk"],
            )
        b.push(move)


def annotate(game, raw, engines, judge, depth=10):
    rows = list(checked(game, json.loads(raw)))
    for r in rows:
        b = chess.Board(r["fen"])
        q = engines.policy(b, nearest_maia_rating(r["stm_rating"]))
        if set(q) != set(b.legal_moves):
            raise ValueError("Incomplete Maia reference")
        r["maia"] = [q[b.parse_uci(m)] for m, _ in r["moves"]]
        r["target"] = label(judge, r["fen"], r["played"], depth)
        if depth == 12:
            r["legal"] = {m.uci(): p for m, p in q.items()}
        r["deeper"] = None
    return dict(digest=hashlib.sha256(raw).hexdigest(), rows=rows)


def collect(run, follow, depth=10):
    folder = ROOT / run
    out = folder / ("labels" if depth == 10 else "depth12")
    out.mkdir(exist_ok=True)
    meta = read(folder / "manifest.json")
    todo = {g["id"]: g for g in sample(meta["per_window"], meta["offset"])}
    deadline = time.monotonic() + 7200
    with MaiaPool() as engines, Search(2) as judge:
        while todo:
            for ident in list(todo):
                browser = folder / f"{ident}.json"
                if not browser.is_file():
                    continue
                game = todo.pop(ident)
                path = out / browser.name
                raw = browser.read_bytes()
                if path.is_file() and read(path)["digest"] == hashlib.sha256(raw).hexdigest():
                    continue
                result = annotate(game, raw, engines, judge, depth)
                temp = path.with_suffix(".partial")
                temp.write_text(json.dumps(result, separators=(",", ":"), allow_nan=False))
                temp.replace(path)
                print(ident, len(result["rows"]), len(todo), "remaining", flush=True)
            if todo:
                if not follow or time.monotonic() > deadline:
                    raise ValueError("Browser data incomplete")
                time.sleep(8)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", choices=["classical", "nnue"])
    p.add_argument("--follow", action="store_true")
    p.add_argument("--depth", type=int, choices=[10, 12], default=10)
    collect(**vars(p.parse_args()))
