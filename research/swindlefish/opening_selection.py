"""Select and verify the November opening correction without loading the study runners."""

import hashlib
import json
import os
from pathlib import Path

ROOT = Path("data/openings")
TRAJECTORIES = ROOT / "trajectories"
REPLICATION = os.environ.get("SWINDLEFISH_OPENING_REPLICATION") == "1"
REPORTS = ROOT if REPLICATION else Path("docs")
BOOK = ROOT / "book.json"
ENGINE = Path("data/v5/Stockfish-sf_16/src/stockfish")
CHOICE = TRAJECTORIES / "candidate.json"
REPLICA_SELECTION = TRAJECTORIES / "replication.sha256"
PROTOCOL = Path("docs/opening-protocol.md")
GAMES_PROTOCOL = Path("docs/opening-games-protocol.md")
BASE = "early_bounded"

# First adjusted half-move and last half-move with a limit on the live update.
METHODS = {
    "early": (1, 0),
    "early_entry": (1, 3),
    "late_entry": (3, 3),
    "early_bounded": (1, 6),
    "late_bounded": (3, 6),
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def choose(panels):
    def eligible(k):
        return all(
            p["steps"]["scores"][k]["new"] == 0
            and p["main"]["vs_base"][k]["loss"][0] < 0
            and p["later"]["vs_base"][k]["loss"][0] < 0
            for p in panels.values()
        )

    def total_change(k):
        return sum(p["main"]["turns"] * p["main"]["vs_base"][k]["loss"][0] for p in panels.values())

    candidates = [k for k in METHODS if eligible(k)]
    fallback = [k for k, (_, stop) in METHODS.items() if stop == 6]
    return min(candidates or fallback, key=total_change), candidates


def inputs():
    return {
        p.name: digest(p)
        for p in (
            PROTOCOL,
            ENGINE,
            BOOK,
            Path("app/src/model/modelV61.json"),
            Path("app/bench/openings.mjs"),
        )
    }


def read_choice():
    choice = json.loads(CHOICE.read_text())
    if choice["inputs"] != inputs():
        raise ValueError("Opening study inputs changed after selection")
    if choose(choice["panels"]) != (choice["name"], choice["eligible"]):
        raise ValueError("Opening method differs from the selection rule")
    return choice


def candidate():
    if REPLICATION:
        if (
            not REPLICA_SELECTION.exists()
            or digest(CHOICE) != REPLICA_SELECTION.read_text().strip()
        ):
            raise ValueError("Run opening_continuity.py develop in replication mode first")
    elif digest(CHOICE) not in GAMES_PROTOCOL.read_text():
        raise ValueError("Selection differs from the published run. See docs/opening-games.md")
    choice = read_choice()
    if choice["name"] != BASE:
        raise ValueError("Expected the early bounded candidate")
    return choice
