"""Compare two-pass allocation with uniform cold Stockfish 16 searches."""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mistake_rows import scalar
from replay_v62 import sample
from rows_v6 import ENGINE, Search
from sample_v6 import key
from score_replay_v62 import check_source, digest
from search_depth11 import boards, sha

from swindlefish.winprob.mistake import value

ROOT = Path("data/next/adaptive")
NODES = 40_000
PROBE = NODES // 2
REFERENCE = 480_000
LINE = re.compile(
    r"info depth (\d+) .*?multipv 1 score (mate|cp) (-?\d+)( \w+bound)? nodes (\d+) .*? pv (\S+)"
)


def positions(job):
    """Sample reviewed decisions with a played reply. Keep both boards together."""
    states = list(boards(job))
    candidates = [
        i for i in range(1, job["plies"] - 1) if states[i][1] == 20 and len(states[i][2]) > 1
    ]
    picks = sorted(candidates, key=lambda i: key(f"adaptive:{job['site']}:{i}"))[:4]
    return [(j, states[j][0], states[j][2]) for i in sorted(picks) for j in (i, i + 1)]


def roster():
    jobs = sample(64, offset=316, month="2026-11")
    if not {j["site"] for j in jobs}.isdisjoint(g["site"] for g in sample(298, month="2026-11")):
        raise ValueError("Prior browser, depth or grading game")
    meta = dict(
        month="2026-11",
        indices=[816, 879],
        games=len(jobs),
        sample=sha(jobs),
        exclusions=check_source(jobs) | {"earlier_replays": 298 * 8},
        engine=digest(ENGINE),
        script=digest(Path(__file__)),
        hash_mb=16,
        nodes=NODES,
        probe=PROBE,
        reference=REFERENCE,
    )
    return jobs, meta


def search(engine, board, *, nodes=None, depth=None):
    ply, fen, legal = board
    if (nodes is None) == (depth is None):
        raise ValueError("Set exactly one search limit")
    limit = f"nodes {nodes}" if nodes else f"depth {depth}"
    start = time.perf_counter()
    engine.send(f"ucinewgame\nposition fen {fen}\ngo {limit}")
    lines = engine.read_until("bestmove")
    trace = [m for line in lines if (m := LINE.match(line))]
    if (
        not trace
        or "info string classical evaluation enabled" not in lines
        or not lines[-1].startswith("bestmove ")
        or lines[-1].split()[1] != trace[-1][6]
        or any(m[6] not in legal for m in trace)
    ):
        raise ValueError(f"Bad SF16 response at ply {ply}")
    spent = int(trace[-1][5])
    # SF16 also prints its interrupted iteration. Bill it but use the previous full PV.
    complete = trace[:-1] if nodes and spent >= nodes else trace
    if not complete or complete[-1][4] or (depth and int(complete[-1][1]) != depth):
        raise ValueError(f"No complete result at ply {ply}")
    tail = [scalar(m[2], m[3]) for m in complete[-3:]]
    return dict(
        target=nodes,
        nodes=spent,
        depth=int(complete[-1][1]),
        move=complete[-1][6],
        cp=tail,
        ms=(time.perf_counter() - start) * 1000,
    )


def priority(row):
    scores = [value(cp) for cp in row["cp"]]
    return max(scores) - min(scores)


def select(probes, game_id, adaptive):
    # Mate searches can reach the engine's maximum depth before using their allocation.
    eligible = [i for i, p in enumerate(probes) if p["nodes"] >= p["target"]]

    def rank(i):
        return (-priority(probes[i]) if adaptive else 0, key(f"control:{game_id}:{i}"))

    return sorted(eligible, key=rank)[: (len(probes) + 3) // 4]


def allocate(engine, states, indices, budget):
    """Divide the balance evenly, deducting actual UCI nodes after each search."""
    results = {}
    for j, i in enumerate(indices):
        target = budget // (len(indices) - j)
        if target < 1:
            raise ValueError("Search exhausted the remaining budget")
        results[str(i)] = search(engine, states[i], nodes=target)
        budget -= results[str(i)]["nodes"]
    return results


def run_game(engine, job):
    states = positions(job)
    n = len(states)
    record = dict(id=job["id"], plies=[b[0] for b in states], boards=sha([b[1] for b in states]))
    budget = n * NODES
    # Rotate timing order by game. No control or reference results enter either selector.
    phases = ["uniform", "two_pass", "depth12", "reference"]
    shift = int(job["id"]) % len(phases)
    for phase in phases[shift:] + phases[:shift]:
        if phase == "uniform":
            record[phase] = list(allocate(engine, states, range(n), budget).values())
        elif phase == "two_pass":
            record["probe"] = probes = [search(engine, b, nodes=PROBE) for b in states]
            balance = budget - sum(p["nodes"] for p in probes)
            for name in ("adaptive", "random"):
                start = time.perf_counter()
                chosen = select(probes, job["id"], name == "adaptive")
                record[name + "_ms"] = (time.perf_counter() - start) * 1000
                record[name] = allocate(engine, states, chosen, balance)
        elif phase == "depth12":
            record[phase] = [search(engine, b, depth=12) for b in states]
        else:
            record[phase] = [search(engine, b, nodes=REFERENCE) for b in states]
    return record


def main():
    jobs, meta = roster()
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / "manifest.json"
    if path.exists():
        if json.loads(path.read_text()) != meta:
            raise ValueError("Pilot inputs changed")
    elif any(ROOT.glob("*.json")):
        raise ValueError("Unversioned data")
    else:
        path.write_text(json.dumps(meta, indent=2) + "\n")
    pending = iter([j for j in jobs if not (ROOT / (j["id"] + ".json")).exists()])
    start = time.monotonic()

    def lane():
        with Search(16) as engine:
            engine.set_option("Use NNUE", "false")
            engine.set_option("MultiPV", "1")
            for job in pending:
                row = run_game(engine, job)
                output = ROOT / (job["id"] + ".json")
                tmp = output.with_suffix(".partial")
                tmp.write_text(json.dumps(row | {"study": sha(meta)}, allow_nan=False))
                tmp.replace(output)
                print(job["id"], len(row["plies"]), round(time.monotonic() - start, 2), flush=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for task in [pool.submit(lane) for _ in range(2)]:
            task.result()


if __name__ == "__main__":
    main()
