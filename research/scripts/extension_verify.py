"""Verify the retained comparison and private builds without fetching games or running models."""

import argparse
import json
from pathlib import Path

from candidate_verify import MANIFEST as PREVIOUS
from candidate_verify import bundle, snapshot
from extension_arena import EVENTS, ROOT, digest, identity
from extension_browser import summarize
from extension_compress import NAMES
from extension_sample import EARLIER, WINDOWS, stamp
from extension_sample import ROOT as CLOCKS

MANIFEST = Path("docs/extension-manifest.json")


def files(directory):
    return [p for p in directory.rglob("*") if p.is_file()]


def overlap(games, expected, arena_ids):
    from search_depth11 import sha

    if sha(games) != expected:
        raise ValueError("Different grading roster")
    return len({identity(g["site"]) for g in games} & arena_ids)


def compare_completed_grading():
    from grading_december import MONTH, OUT
    from grading_search import ROOT as GRADING
    from replay_v62 import sample

    if not OUT.exists():
        print("No completed December grading result. Overlap is unknown.")
        return
    completed = json.loads(OUT.read_text())
    games = sample(250, offset=48, source=GRADING, month=MONTH)
    ids = {
        r["game"] for e in EVENTS for r in json.loads((ROOT / (e + ".json")).read_text())["rows"]
    }
    print("Shared games with completed grading study", overlap(games, completed["sample"], ids))


def verify():
    if snapshot() != json.loads(PREVIOUS.read_text()):
        raise ValueError("Original candidate changed")
    for i in range(WINDOWS):
        if stamp(i) != json.loads((CLOCKS / f"{i}.json").read_text()):
            raise ValueError("Stale clock panel")
    source = list(Path("app/extension").glob("*.*")) + list(
        Path("research/scripts").glob("extension_*.py")
    )
    source.extend(
        [PREVIOUS, Path("docs/extension-protocol.md"), Path("research/scripts/next_clock_scope.py")]
    )
    reports = [
        Path("docs/extension-" + k + ".json")
        for k in (
            "clocks",
            "scope",
            "december",
            "november-compression",
            "december-compression",
            "browser",
        )
    ]
    arenas = [ROOT / (e + ext) for e in EVENTS for ext in (".json", ".ndjson")]
    arenas += [ROOT / "check.pgn", ROOT / "december.json", ROOT / "replay.json"]
    packed = [ROOT / (name + ".onnx") for name in NAMES]
    packed.extend(
        ROOT / f"{month}-{name}.json" for month in ("november", "december") for name in NAMES
    )
    browser = json.loads(Path("docs/extension-browser.json").read_text())
    choices = {}
    for label in ("ios", "desktop"):
        for p in ROOT.glob(label + "-*.json"):
            record = json.loads(p.read_text())
            if ("iPhone" in record["ua"]) != (label == "ios") or record.get("error"):
                continue
            measurements, picks = summarize(record)
            if measurements == browser[label]:
                choices[label] = picks
                break
        else:
            raise ValueError("Missing original worker measurements")
    for name, picks in choices["ios"].items():
        different = sum(a != b for a, b in zip(picks, choices["desktop"][name], strict=True))
        if different != browser["differences"][name]:
            raise ValueError("Different browser predictions")
    build = ROOT / "build-dynamic8"
    if "Private test · Maia-3 dynamic8" not in (build / "index.html").read_text():
        raise ValueError("Missing private build label")
    if digest(build / "maia/maia3.onnx") != digest(ROOT / "dynamic8.onnx"):
        raise ValueError("Wrong deployed model")
    if any(
        p.suffix not in {".js", ".mjs", ".onnx", ".wasm", ".html", ".css"} for p in files(build)
    ):
        raise ValueError("Unexpected private build contents")
    return dict(
        source=bundle(source),
        arenas=bundle(arenas),
        development=bundle(EARLIER / f"{i}.parquet" for i in range(WINDOWS)),
        clock_data=bundle(files(CLOCKS)),
        compressed=bundle(packed),
        build=bundle(files(build)),
        reports=bundle(reports),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    current = verify()
    if args.record:
        with MANIFEST.open("x") as f:
            print(json.dumps(current, indent=2), file=f)
    elif current != json.loads(MANIFEST.read_text()):
        raise ValueError("Study files changed")
    else:
        print("Verified inputs, searches, compressed models, worker timings, reports and builds")
        compare_completed_grading()
