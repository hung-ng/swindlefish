"""Reproduce each search in a complete classical depth-12 review."""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from replay_v62 import public, sample
from rows_v6 import ENGINE, Search
from score_replay_v62 import check_source, digest
from search_depth11 import boards, convert, search, sha

ROOT = Path("data/grading")
PLAN = Path("docs/grading-protocol.md")


def november():
    games = sample(250, offset=48)
    seen = {j["site"] for j in sample(48)}
    if len(seen) != 384 or not seen.isdisjoint(j["site"] for j in games):
        raise ValueError("Previous browser game")
    check_source(games)
    return games


def output(folder, job, engine, cache):
    path = folder / (job["id"] + ".json")
    key = sha(public(job))
    if path.is_file():
        record = json.loads(path.read_bytes())
        if record["game"] != key or len(record["lines"]) != job["plies"] + 1:
            raise ValueError("Wrong search cache")
        return
    lines = []
    for fen, width, legal, _ in boards(job):
        k = (fen, width)
        moves = cache.get(k)
        if moves is None:
            moves = convert(search(engine, fen, width, "classical", legal)[0])
            if len(cache) < 25000:
                cache[k] = moves
        lines.append(moves)
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(dict(game=key, lines=lines), separators=(",", ":")))
    tmp.replace(path)


def settings(games, plan):
    return dict(
        games=len(games),
        sample=sha(games),
        engine=digest(ENGINE),
        protocol=digest(plan),
        depth=12,
        hash_mb=16,
        evaluator="classical",
    )


def run(games, folder, workers, plan=PLAN):
    folder.mkdir(parents=True, exist_ok=True)
    cache = {}
    manifest = settings(games, plan)
    stamp = folder / "manifest.json"
    if not stamp.exists() and any(folder.glob("*.json")):
        raise ValueError("Unversioned searches")
    if stamp.exists() and json.loads(stamp.read_bytes()) != manifest:
        raise ValueError("Different study or engine")
    stamp.write_text(json.dumps(manifest, indent=2) + "\n")
    jobs = iter(games)
    start = time.monotonic()
    print(len(games), "games", sum(j["plies"] for j in games), "plies", flush=True)

    def lane():
        with Search(16) as engine:
            engine.send("setoption name Use NNUE value false")
            for job in jobs:
                output(folder, job, engine, cache)
                print(job["id"], job["plies"], round(time.monotonic() - start, 1), flush=True)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for task in as_completed([pool.submit(lane) for _ in range(workers)]):
            task.result()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=7, choices=range(1, 11))
    run(november(), ROOT / "november", p.parse_args().workers)
