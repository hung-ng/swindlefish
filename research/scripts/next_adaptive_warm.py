"""Hold the most uncertain board in one engine while the other probes the next."""

from __future__ import annotations

import json
import time
from pathlib import Path
from statistics import fmean

from next_adaptive import NODES, PROBE, ROOT, allocate, positions, roster, search, select
from next_adaptive_nnue import FOLDER as NNUE
from next_adaptive_nnue import settings, subset
from next_adaptive_score import audit, cost, errors, outputs, paired
from rows_v6 import Search
from score_replay_v62 import digest
from search_depth11 import sha

FOLDER = ROOT / "warm"
REPORT = Path("docs/next-adaptive-warm.json")
ARMS = ("uniform", "cold", "warm")


class SameBoard:
    """Keep Stockfish's table and heuristics when restarting the identical position."""

    def __init__(self, engine, fen):
        self.engine = engine
        self.fen = fen
        self.read_until = engine.read_until

    def send(self, message):
        if not message.startswith(f"ucinewgame\nposition fen {self.fen}\ngo nodes "):
            raise ValueError("Warm search changed boards")
        self.engine.send(message.removeprefix("ucinewgame\n"))


def tournament(engines, states, block):
    """The current winner always occupies the idle process."""
    if not 1 <= len(states) <= 4:
        raise ValueError("Use up to four boards")
    probes = []
    active = 0
    ms = 0
    for j, board in enumerate(states):
        probes.append(search(engines[active], board, nodes=PROBE))
        start = time.perf_counter()
        pick = select(probes, block, True)
        if pick == [j]:
            active = 1 - active
        ms += (time.perf_counter() - start) * 1000
    return probes, ms, pick, active


def trial(engines, states, game_id):
    # Repeat uniform for timing under this serial schedule.
    def uniform():
        return list(allocate(engines[0], states, range(len(states)), len(states) * NODES).values())

    record = dict(probe=[], cold={}, warm={}, cold_ms=0, warm_ms=0)
    if int(game_id) % 2:
        record["uniform"] = uniform()
    for offset in range(0, len(states), 4):
        block = states[offset : offset + 4]
        probes, ms, pick, active = tournament(engines, block, f"{game_id}:{offset}")
        record["probe"].extend(probes)
        record["cold_ms"] += ms
        record["warm_ms"] += ms
        if not pick:
            continue
        i = pick[0]
        balance = len(block) * NODES - sum(p["nodes"] for p in probes)
        modes = ["cold", "warm"]
        if (int(game_id) + offset // 4) % 2:
            modes.reverse()
        for mode in modes:
            engine = (
                engines[active] if mode == "cold" else SameBoard(engines[1 - active], block[i][1])
            )
            record[mode][str(offset + i)] = search(engine, block[i], nodes=balance)
    if "uniform" not in record:
        record["uniform"] = uniform()
    return record


def verify_same_search(new, original):
    for a, b in zip(new, original, strict=True):
        if any(a[k] != b[k] for k in ("nodes", "depth", "move", "cp", "target")):
            raise ValueError("Serial replay of a cold search changed")


def summarize(records, judge):
    scores = {name: [errors(outputs(r, name), r[judge]) for r in records] for name in ARMS}
    metrics = scores["uniform"][0].keys()
    means = {
        name: {k: fmean(s[k] for s in games) for k in metrics} for name, games in scores.items()
    }
    deltas = {
        "warm_minus_" + control: {
            k: paired([s[k] for s in scores["warm"]], [s[k] for s in scores[control]])
            for k in metrics
        }
        for control in ("uniform", "cold")
    }
    return dict(game_means=means, paired=deltas)


def main():
    jobs, meta = roster()
    stamp = settings(meta)
    study = dict(primary=sha(meta), script=digest(Path(__file__)), block=4)
    FOLDER.mkdir(exist_ok=True)
    records = []
    with Search(16) as first, Search(16) as second:
        for engine in (first, second):
            engine.set_option("Use NNUE", "false")
            engine.set_option("MultiPV", "1")
        for job in subset(jobs):
            name = job["id"] + ".json"
            primary = json.loads((ROOT / name).read_text())
            audit(job, primary, meta)
            neural = json.loads((NNUE / name).read_text())
            if neural["study"] != stamp or neural["boards"] != primary["boards"]:
                raise ValueError("Mismatched NNUE reference")
            path = FOLDER / name
            if not path.exists():
                output = trial((first, second), positions(job), job["id"])
                temp = path.with_suffix(".partial")
                temp.write_text(json.dumps(output | dict(study=study, boards=primary["boards"])))
                temp.replace(path)
            row = json.loads(path.read_text())
            if row["study"] != study or row["boards"] != primary["boards"]:
                raise ValueError("Changed follow-up")
            for name in ("uniform", "probe"):
                verify_same_search(row[name], primary[name])
            for offset in range(0, len(row["probe"]), 4):
                block = row["probe"][offset : offset + 4]
                target = NODES * len(block) - sum(p["nodes"] for p in block)
                pick = select(block, f"{job['id']}:{offset}", True)
                expected = {str(offset + i): target for i in pick}
                for arm in ("warm", "cold"):
                    actual = {
                        k: p["target"] for k, p in row[arm].items() if int(k) // 4 == offset // 4
                    }
                    if actual != expected:
                        raise ValueError("Unequal follow-up budget or selection")
            records.append(row | dict(reference=primary["reference"], nnue=neural["rows"]))
            print(job["id"], len(row["probe"]), flush=True)
    total = sum(len(r["probe"]) for r in records)
    report = dict(
        study=study,
        games=len(records),
        boards=total,
        target_nodes=total * NODES,
        costs={name: cost(records, name) for name in ARMS},
        classical=summarize(records, "reference"),
        nnue=summarize(records, "nnue"),
    )
    REPORT.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
