"""Test the fixed move predictor on a separate set of public, completed arenas."""

import argparse
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from candidate_sample import DIGEST, NETWORK, Search, convert, decisions, digest, label, search
from next_policy_data import identity
from rows_v6 import ENGINE
from sample_v6 import key
from search_depth11 import sha

ROOT = Path("data/extension")
EVENTS = {
    "MawiPAur": (60, 0),
    "ksyu5U1j": (60, 1),
    "xDExUsQb": (60, 0),
    "ENaw3aFE": (300, 0),
    "CBe8ihNS": (60, 0),
    "645S6OP0": (180, 0),
    "rQh898qm": (300, 0),
    "6nhOQsgy": (180, 0),
    "cmHIrl02": (600, 0),
}
LIMIT = 180


def fetch():
    ROOT.mkdir(parents=True, exist_ok=True)
    exports = [(event, ROOT / (event + ".ndjson")) for event in EVENTS]
    for event, path in [*exports, ("ENaw3aFE", ROOT / "check.pgn")]:
        if path.exists():
            continue
        url = f"https://lichess.org/api/tournament/{event}/games?clocks=true&evals=false&opening=false"
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/x-chess-pgn"
                if path.suffix == ".pgn"
                else "application/x-ndjson",
                "User-Agent": "Swindlefish/1.0 local chess model evaluation",
            },
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read()
        if not data:
            raise ValueError("Empty export")
        if path.suffix == ".ndjson" and any(
            json.loads(line)["arenaTour"]["id"] != event
            for line in data.splitlines()
            if line.strip()
        ):
            raise ValueError("Unexpected tournament export")
        tmp = path.with_suffix(".partial")
        tmp.write_bytes(data)
        tmp.replace(path)
        print(event, len(data), flush=True)
        time.sleep(1)


def parse(g, event):
    if g.get("arenaTour", {}).get("id") != event or g["variant"] != "standard" or not g["rated"]:
        raise ValueError("Unexpected tournament")
    if datetime.fromtimestamp(g["createdAt"] / 1000, UTC).strftime("%Y-%m") != "2026-12":
        raise ValueError("Wrong month")
    if g["status"] not in {"mate", "resign", "outoftime", "draw", "stalemate", "timeout"}:
        return
    base, inc = EVENTS[event]
    if (g["clock"]["initial"], g["clock"]["increment"]) != (base, inc):
        raise ValueError("Unexpected time control")
    players = [g["players"][side] for side in ("white", "black")]
    if any(
        p.get("berserk")
        or not p.get("rating")
        or not p.get("user", {}).get("id")
        or p["user"].get("title") == "BOT"
        for p in players
    ):
        return
    moves = g.get("moves", "").split()
    times = g.get("clocks", [])
    # Resignations and flags can add one clock after the last played move.
    if len(times) == len(moves) + 1:
        times = times[:-1]
    if len(moves) < 2 or len(times) != len(moves) or min(times) < 0:
        return
    # API times are centiseconds. Some exports encode a small offset on the starting clocks.
    if any(abs(t / 100 - base) > 1 for t in times[:2]):
        return
    return dict(
        site="https://lichess.org/" + g["id"],
        moves=moves,
        base_seconds=base,
        increment=inc,
        starts=(base, base),
        clock=[(t + 50) // 100 for t in times],
        white_elo=players[0]["rating"],
        black_elo=players[1]["rating"],
        accounts=[key(p["user"]["id"].lower()).hex()[:24] for p in players],
    )


def roster(event):
    source = ROOT / (event + ".ndjson")
    raw = [json.loads(line) for line in source.read_text().splitlines() if line.strip()]
    games = [game for g in raw if (game := parse(g, event))]
    if not games:
        raise ValueError("Empty arena")
    games.sort(key=lambda g: key("later:" + g["site"]))
    return games[:LIMIT], dict(
        total=len(raw), eligible=len(games), selected=min(LIMIT, len(games)), source=digest(source)
    )


def jobs():
    games, seen = {}, set()
    for event in EVENTS:
        group, meta = roster(event)
        for g in group:
            uid = identity(g["site"])
            if uid in seen:
                raise ValueError("Repeated arena game")
            seen.add(uid)
        games[event] = (group, meta)
    return games


def search_key(games):
    if digest(NETWORK) != DIGEST:
        raise ValueError("Different network")
    scripts = Path(__file__).parent
    return dict(
        games=sha(games),
        engine=digest(ENGINE),
        network=DIGEST,
        classical=dict(depth=12, width=20, hash_mb=16),
        nnue=dict(depth=10, hash_mb=2),
        scripts={
            name: digest(scripts / f"{name}.py")
            for name in (
                "extension_arena",
                "candidate_sample",
                "next_policy_data",
                "rows_v6",
                "mistake_rows",
                "search_depth11",
            )
        },
    )


def read_search(path, expected):
    record = json.loads(path.read_text())
    if record["source"] != expected or record["checksum"] != sha(record["rows"]):
        raise ValueError("Stale or damaged decision search")
    return record["rows"]


def search_games(path, games):
    key = search_key(games)
    if path.exists():
        return read_search(path, key)
    classical, nnue = key["classical"], key["nnue"]
    rows = []
    with Search(classical["hash_mb"]) as engine, Search(nnue["hash_mb"]) as judge:
        engine.send("setoption name Use NNUE value false")
        judge.send(
            "setoption name Use NNUE value true\nsetoption name EvalFile value "
            + str(NETWORK.resolve())
        )
        judge.ready()
        for game in games:
            for row in decisions(game):
                x = row["x"]
                fen = x["history"][-1]
                found, _ = search(
                    engine,
                    fen,
                    classical["width"],
                    "classical",
                    set(x["moves"]),
                    depth=classical["depth"],
                )
                row.update(
                    game=identity(game["site"]),
                    sf=convert(found),
                    judge=label(judge, fen, row["played"], nnue["depth"]),
                )
                rows.append(row)
    if key != search_key(games):
        raise ValueError("Search inputs changed during analysis")
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(dict(source=key, rows=rows, checksum=sha(rows))))
    tmp.replace(path)
    return rows


def evaluate(item):
    event, (games, _) = item
    rows = search_games(ROOT / (event + ".json"), games)
    print(event, len(games), len(rows), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["fetch", "search"])
    if parser.parse_args().mode == "fetch":
        fetch()
    else:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(evaluate, jobs().items()))
