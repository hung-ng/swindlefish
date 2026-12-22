"""Compare human reply risk, adaptive opening forecasts and mate-aware returns."""

import argparse
import json
from pathlib import Path

from swindlefish.opening_selection import BASE, CHOICE, TRAJECTORIES, candidate, digest

SELECTION = Path("docs/opening-selection.json")
PLAN = Path("docs/opening-tactics-protocol.md")
FIT = TRAJECTORIES / "defense.json"


def load_defense():
    """Check the original training inputs without executing the frozen training script."""
    model = json.loads(FIT.read_text())
    expected = {
        "plan": digest(PLAN),
        "candidate": digest(CHOICE),
        "features": digest(Path(__file__).with_name("opening_defense.py")),
    }
    if model["inputs"] != expected:
        raise ValueError("The fitted defense inputs changed")
    return model


def verify_selection():
    """Check the original two fits before using them on another month."""
    selected = json.loads(SELECTION.read_text())["candidates"]
    files = {BASE: CHOICE, "equal": FIT}
    if selected.keys() != files.keys():
        raise ValueError("Unexpected opening candidates")
    for name, path in files.items():
        record = selected[name]
        if path.name != record["source"] or digest(path) != record["sha256"]:
            raise ValueError(f"{name} differs from the November selection")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("search", "score", "verify"))
    parser.add_argument("--workers", type=int, default=6, choices=range(1, 11))
    args = parser.parse_args()
    model = load_defense()
    choice = candidate()
    if args.stage == "verify":
        verify_selection()
        print("Verified the November early_bounded and equal fits")
        return

    from opening_tactics_report import score, search

    if args.stage == "search":
        search(choice, model, args.workers)
    else:
        score(choice, model)


if __name__ == "__main__":
    main()
