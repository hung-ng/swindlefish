"""Replay the fixed November policies on later arena decisions and measure paired errors."""

import hashlib
import json
import re
import subprocess
from pathlib import Path

import numpy as np
from candidate_replay import CACHE, CHECKS, sources
from candidate_score import compare, policy_test
from compact_reports import write_report
from extension_arena import EVENTS, ROOT, decisions, digest, identity, jobs, read_search, search_key
from next_policy import independent_games
from rows_v6 import parse

from swindlefish.winprob.mistake import value


def load():
    rows, players, events, counts = [], {}, {}, {}
    for event, (games, meta) in jobs().items():
        it = iter(read_search(ROOT / (event + ".json"), search_key(games)))
        for game in games:
            gid = identity(game["site"])
            for expected in decisions(game):
                row = next(it)
                if (
                    row["game"] != gid
                    or row["x"] != expected["x"]
                    or row["played"] != expected["played"]
                ):
                    raise ValueError("Changed decision")
                uci = [u for u, _, _ in row["sf"]]
                moves = expected["x"]["moves"]
                if (
                    len(set(uci)) != len(uci)
                    or len(uci) != min(20, len(moves))
                    or not set(uci) <= set(moves)
                ):
                    raise ValueError("Different candidates")
                rows.append(row)
                players[gid] = set(game["accounts"])
                events[gid] = event
        if next(it, None) is not None:
            raise ValueError("Unexpected decisions")
        counts[event] = {k: meta[k] for k in ("total", "eligible", "selected")}
    return rows, players, events, counts


def crosscheck():
    path = ROOT / "check.pgn"
    lookup = {g["site"].split("/")[-1]: g for g in jobs()["ENaw3aFE"][0]}
    verified = set()
    for text in re.split(r"\n+(?=\[Event )", path.read_text()):
        if not text.strip():
            continue
        g = parse(text.strip())
        if g and (uid := g["site"].split("/")[-1]) in lookup:
            expected = lookup[uid]
            if any(
                g[k] != expected[k]
                for k in ("moves", "clock", "base_seconds", "increment", "white_elo", "black_elo")
            ):
                raise ValueError("Export formats disagree")
            verified.add(uid)
    if verified != lookup.keys():
        raise ValueError("Incomplete PGN check")
    return len(verified)


def check_reference():
    stamp = CACHE.with_name("replay.json")
    if json.loads(stamp.read_text()) != dict(inputs=sources(), output=digest(CACHE)):
        raise ValueError("Stale candidate replay")
    return digest(stamp)


def predict(rows, path=ROOT / "december.json"):
    payload = dict(clocks=[], turns=[dict(x=r["x"], sf=r["sf"]) for r in rows], special=CHECKS)
    text = json.dumps(payload, allow_nan=False)
    stamp = path.with_name("replay.json")
    meta = dict(
        inputs=hashlib.sha256(text.encode()).hexdigest(),
        reference=check_reference(),
    )
    if not stamp.exists():
        out = subprocess.run(
            ["node", "candidate/score.mjs"],
            cwd="app",
            input=text,
            text=True,
            stdout=subprocess.PIPE,
            check=True,
        )
        if check_reference() != meta["reference"]:
            raise ValueError("Candidate changed during replay")
        path.write_text(out.stdout)
        stamp.write_text(json.dumps(dict(**meta, output=digest(path))))
    if json.loads(stamp.read_text()) != dict(**meta, output=digest(path)):
        raise ValueError(f"Stale replay in {path}")
    return json.loads(path.read_text())


def outcomes(rows, predictions):
    group = np.unique([r["game"] for r in rows], return_inverse=True)[1]
    first, risk = [], []
    for r, pair in zip(rows, predictions, strict=True):
        y = r["x"]["moves"].index(r["played"])
        before, after = r["judge"]
        label = value(before) - value(after) > 0.05
        first.append([np.argmax(p["p"]) == y for p in pair])
        risk.append([(p["risk"] - label) ** 2 for p in pair])
    return group, np.array(first), np.array(risk)


def run():
    rows, players, events, counts = load()
    checked = crosscheck()
    print("Cross-checked", checked, "games. Scoring", len(rows), "decisions", flush=True)
    result = predict(rows)
    selected, accounts = independent_games(set(), players)
    summary = policy_test(rows, result, selected)
    predictions = result["predictions"]
    event_ids = np.array([events[r["game"]] for r in rows])
    group, first, risk = outcomes(rows, predictions)
    for event in EVENTS:
        mask = event_ids == event
        g = np.unique(group[mask], return_inverse=True)[1]
        counts[event].update(
            turns=int(mask.sum()), first=compare(g, *first[mask].T), brier=compare(g, *risk[mask].T)
        )
    write_report(
        Path("docs/extension-december.json"),
        dict(pgn_check=checked, accounts=accounts, summary=summary, events=counts),
    )


if __name__ == "__main__":
    run()
