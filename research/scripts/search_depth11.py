"""Make paired full-game Stockfish 16 searches for the depth experiment."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import chess
from browser_nnue_v61 import DIGEST, NET
from mistake_rows import LINE, label, scalar
from replay_v62 import ROOT as PREVIOUS
from replay_v62 import public, sample
from rows_v6 import ENGINE, Search, parse
from score_replay_v62 import check_source, digest

ROOT = Path("data/depth11")
MODES = {"classical": 12, "nnue": 12, "fast": 11}


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def roster():
    jobs = sample(32, offset=16)
    if not {j["site"] for j in jobs}.isdisjoint(g["site"] for g in sample(16)):
        raise ValueError("Earlier browser game reused")
    counts = check_source(jobs)
    if digest(ENGINE.parent / NET) != DIGEST:
        raise ValueError("Unexpected network")
    manifest = dict(
        sample=sha(jobs),
        games=len(jobs),
        exclusions=counts | {"replay": 128},
        plies=sum(j["plies"] for j in jobs),
        engine=digest(ENGINE),
        network=DIGEST,
        depths=MODES,
        hash_mb=16,
        judge_depth=10,
        judge_hash_mb=2,
        protocol=digest(Path("docs/depth11-protocol.md")),
    )
    return jobs, manifest


def search(engine, fen, width, mode, legal, *, depth=None):
    if depth is None:
        depth = MODES[mode]
    started = time.perf_counter()
    engine.send(
        f"setoption name MultiPV value {width}\nucinewgame\nposition fen {fen}\ngo depth {depth}"
    )
    results = {}
    expected = (
        "classical evaluation enabled"
        if mode == "classical"
        else f"NNUE evaluation using {NET} enabled"
    )
    active = False
    for line in engine.read_until("bestmove"):
        if line.startswith("info string " + expected):
            active = True
        if line.startswith(f"info depth {depth} ") and (m := LINE.search(line)):
            results[int(m[1])] = [m[4], m[2], int(m[3])]
        if line.startswith("bestmove"):
            n = min(len(legal), width)
            if (
                not active
                or set(results) != set(range(1, n + 1))
                or len({v[0] for v in results.values()}) != n
            ):
                raise ValueError(f"Incomplete {mode} search {fen}")
            if any(m[0] not in legal for m in results.values()) or (
                n and results[1][0] != line.split()[1]
            ):
                raise ValueError("Illegal or inconsistent best move")
            return [results[i + 1] for i in range(n)], (time.perf_counter() - started) * 1000
    raise RuntimeError("No bestmove")


def convert(rows):
    return [
        [uci, scalar(kind, score), abs(score) if kind == "mate" else None]
        for uci, kind, score in rows
    ]


def verify():
    path = PREVIOUS / "isolated" / "search.jsonl"
    _, *cases = map(json.loads, path.read_text().splitlines())
    if len(cases) != 48:
        raise ValueError("Expected the 24 matched browser boards at each width")
    moves = 0
    for mode in MODES:
        with Search(16) as engine:
            engine.send("setoption name Use NNUE value " + str(mode != "classical").lower())
            for case in cases:
                fen = case["fen"]
                rows, _ = search(
                    engine,
                    fen,
                    case["lines"],
                    mode,
                    {m.uci() for m in chess.Board(fen).legal_moves},
                )
                if rows != case[mode]["moves"]:
                    raise ValueError("Browser mismatch")
                moves += len(rows)
        print(mode, len(cases), "exact matches", flush=True)
    return dict(searches=len(cases) * len(MODES), moves=moves, digest=digest(path))


def boards(job):
    board = chess.Board()
    moves = parse(job["pgn"])["moves"]
    for idx in range(len(moves) + 1):
        own = idx < len(moves) and board.turn == job["white"]
        move = board.parse_san(moves[idx]) if idx < len(moves) else None
        yield board.fen(), 20 if own else 1, {m.uci() for m in board.legal_moves}, move
        if move:
            board.push(move)


def process(job, manifest):
    path = ROOT / "games" / (job["id"] + ".json")
    if path.exists():
        saved = json.loads(path.read_text())
        if saved["study"] != manifest or saved["game"] != public(job):
            raise ValueError("Unmatched search cache")
        return job["id"], "cached"
    rows = list(boards(job))
    base = dict(study=manifest, game=public(job), modes={}, targets=[])
    # Rotate the order so that a slower or busier period affects all settings.
    modes = list(MODES)
    k = int(job["id"]) % len(modes)
    with Search(16) as engine:
        for mode in modes[k:] + modes[:k]:
            engine.send("setoption name Use NNUE value " + str(mode != "classical").lower())
            output = []
            for fen, width, legal, _ in rows:
                moves, ms = search(engine, fen, width, mode, legal)
                output.append(dict(moves=convert(moves), ms=ms))
            base["modes"][mode] = output
    with Search(2) as judge:
        for i, (fen, width, legal, move) in enumerate(rows):
            if i and width == 20 and len(legal) > 1:
                base["targets"].append(
                    dict(i=i, played=move.uci(), score=label(judge, fen, move.uci(), 10))
                )
    temp = path.with_suffix(".partial")
    temp.write_text(json.dumps(base, separators=(",", ":"), allow_nan=False))
    temp.replace(path)
    return job["id"], job["plies"]


def main(workers):
    jobs, manifest = roster()
    folder = ROOT / "games"
    folder.mkdir(parents=True, exist_ok=True)
    spec = ROOT / "manifest.json"
    if spec.exists() and json.loads(spec.read_text()) != manifest:
        raise ValueError("Study inputs changed")
    spec.write_text(json.dumps(manifest, indent=2) + "\n")
    print(manifest["games"], manifest["plies"], "plies", flush=True)
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = [pool.submit(process, j, sha(manifest)) for j in jobs]
        try:
            for i, t in enumerate(as_completed(tasks)):
                print(i + 1, *t.result(), round(time.monotonic() - start, 1), flush=True)
        except BaseException:
            for t in tasks:
                t.cancel()
            raise


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    if args.verify:
        ROOT.mkdir(parents=True, exist_ok=True)
        (ROOT / "parity.json").write_text(json.dumps(verify(), indent=2) + "\n")
    else:
        main(args.workers)
