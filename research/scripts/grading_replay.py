"""Replay recorded searches through the app. Keep game-level records in data/."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path

from grading_search import PLAN, ROOT, november, settings
from label_replay_v62 import read
from replay_v62 import public
from score_replay_v62 import digest
from search_depth11 import sha


def sources():
    src = Path("app/src")
    files = [
        Path("app/bench/grading.mjs"),
        Path("app/package-lock.json"),
        Path("research/scripts/maia_v62.mjs"),
        *(Path(f"data/v62/maia/maia-{band}.onnx") for band in range(1100, 2000, 100)),
        Path("data/v62/maia/node_modules/onnxruntime-web/package.json"),
        *src.glob("model/*.json"),
    ]
    for directory in ["model", "review", "engine", "lichess"]:
        files.extend(p for p in (src / directory).glob("*.ts") if not p.name.endswith(".test.ts"))
    return {str(p): digest(p) for p in sorted(files)}


def validate(games, folder, plan):
    manifest = read(folder / "manifest.json")
    if manifest != settings(games, plan):
        raise ValueError("Wrong search manifest")


def records(job, folder):
    path = folder / (job["id"] + ".json")
    record = read(path)
    if record["game"] != sha(public(job)) or len(record["lines"]) != job["plies"] + 1:
        raise ValueError("Wrong search cache")
    return record["lines"], digest(path)


def replay(games, folder, plan=PLAN, *, wait=False):
    validate(games, folder, plan)
    out = folder / "reviews"
    out.mkdir(exist_ok=True)
    stamp = out / "manifest.json"
    versions = dict(files=sources(), search=digest(folder / "manifest.json"))
    if stamp.exists() and read(stamp) != versions:
        raise ValueError("Different app or input. Start a new review directory.")
    if not stamp.exists() and any(out.iterdir()):
        raise ValueError("Unversioned reviews")
    stamp.write_text(json.dumps(versions, indent=2) + "\n")
    with subprocess.Popen(
        ["node", "bench/grading.mjs"],
        cwd="app",
        text=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    ) as node:
        try:
            for index, game in enumerate(games, 1):
                name = game["id"] + ".json"
                deadline = time.monotonic() + 600
                while wait and not (folder / name).is_file() and time.monotonic() < deadline:
                    time.sleep(2)
                lines, source = records(game, folder)
                path = out / name
                if path.is_file():
                    if read(path)["source"] != source:
                        raise ValueError("Search changed after review")
                    continue
                print(json.dumps(dict(job=public(game), lines=lines)), file=node.stdin, flush=True)
                reply = node.stdout.readline()
                if not reply:
                    raise RuntimeError("Trial stopped at game " + game["id"])
                review = json.loads(reply)
                if review["id"] != game["id"] or len(review["rows"]) != game["plies"]:
                    raise ValueError("Review mismatch")
                tmp = path.with_suffix(".partial")
                tmp.write_text(json.dumps(review | dict(source=source), allow_nan=False))
                tmp.replace(path)
                if index % 50 == 0:
                    print("Reviewed", index, flush=True)
        finally:
            node.stdin.close()
            try:
                node.wait(timeout=30)
            except subprocess.TimeoutExpired:
                node.kill()
                raise
        if node.returncode:
            raise RuntimeError("Trial replay failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wait", action="store_true", help="Replay while searches are running")
    replay(november(), ROOT / "november", wait=parser.parse_args().wait)
