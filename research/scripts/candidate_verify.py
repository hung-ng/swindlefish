"""Check the retained private study, browser assets and aggregate reports without inference."""

import argparse
import hashlib
import json
from pathlib import Path

from candidate_replay import CACHE, ROOT, WINDOWS, digest, inputs, sources
from candidate_score import REPORT
from next_policy_verify import MAIA3

MANIFEST = Path("docs/candidate-manifest.json")


def bundle(paths):
    values = {p.as_posix(): digest(p) for p in sorted(paths)}
    if not values or any(Path(name).is_absolute() for name in values):
        raise ValueError("Expected a nonempty group of relative input paths")
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def check_build():
    build = ROOT / "build"
    if "Private candidate" not in (build / "index.html").read_text():
        raise ValueError("Wrong review build")
    files = [p for p in build.rglob("*") if p.is_file()]
    if any(p.suffix not in {".js", ".mjs", ".onnx", ".css", ".html", ".wasm"} for p in files):
        raise ValueError("Unexpected build asset")
    for name in ("policy.mjs", "worker3.mjs", "maia3.onnx"):
        source = ROOT if name.endswith(".onnx") else Path("app/candidate")
        if digest(build / "maia" / name) != digest(source / name):
            raise ValueError(f"Stale private asset {name}")
    if any((Path("app/dist") / "maia" / n).exists() for n in ("maia3.onnx", "worker3.mjs")):
        raise ValueError("Candidate assets in public build")
    return bundle(files)


def snapshot():
    for i in range(WINDOWS):
        expected = dict(
            inputs=inputs(i),
            table=digest(ROOT / f"{i}.parquet"),
            policy=digest(ROOT / f"{i}.jsonl"),
        )
        if json.loads((ROOT / f"{i}.json").read_text()) != expected:
            raise ValueError(f"Changed window {i}")
    if json.loads((ROOT / "replay.json").read_text()) != dict(
        inputs=sources(), output=digest(CACHE)
    ):
        raise ValueError("Changed app replay")
    older = [
        Path(path.format(i=i))
        for i in range(WINDOWS)
        for path in (
            "data/v5/raw/2026-11-{i}.jsonl",
            "data/v6/windows/2026-09-{i}.zst",
            "data/v6/windows/2026-10-{i}.zst",
            "data/v61/windows/2026-11-{i}.zst",
            "data/next/fresh/{i}.zst",
        )
    ]
    paths = list(Path("app/candidate").glob("*.*")) + list(
        Path("research/scripts").glob("candidate_*.py")
    )
    paths += [
        Path("research/scripts") / (name + ".py")
        for name in (
            "next_fresh",
            "next_fresh_sample",
            "next_policy",
            "next_policy_data",
            "next_policy_models",
            "next_score",
            "next_time",
            "next_warning",
            "maia_v62",
            "sample_v5",
        )
    ]
    paths += [
        Path("docs") / name
        for name in (
            "grading-freeze.json",
            "candidate-protocol.md",
            "next-time.json",
            "next-warning.json",
        )
    ]
    paths += [MAIA3 / (s + ".py") for s in ("models", "dataset", "model_registry", "utils")]
    return dict(
        study=bundle(paths),
        earlier=bundle(older),
        windows=bundle(ROOT / f"{i}.zst" for i in range(WINDOWS)),
        clocks=bundle(ROOT / f"{i}.parquet" for i in range(WINDOWS)),
        decisions=bundle(ROOT / f"{i}.jsonl" for i in range(WINDOWS)),
        checkpoint=digest(Path("data/next/policy/maia3-5m.pt")),
        export=digest(ROOT / "maia3.onnx"),
        predictions=digest(CACHE),
        build=check_build(),
        results=digest(REPORT),
        browser=digest(Path("docs/candidate-browser.json")),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true", help="Create a new manifest once")
    record = parser.parse_args().record
    current = snapshot()
    if record:
        with MANIFEST.open("x") as stream:
            print(json.dumps(current, indent=2), file=stream)
    elif current != json.loads(MANIFEST.read_text()):
        raise ValueError("Retained candidate differs from the recorded test")
    else:
        print("Verified study, earlier samples, searches, predictions, private build and reports")
