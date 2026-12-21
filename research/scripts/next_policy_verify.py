"""Check the exact local study files against the recorded November comparison."""

import hashlib
import json
from pathlib import Path

from next_policy_data import NOV, OUT, SPLITS
from next_policy_models import CHECKSUM, USE

MANIFEST = Path("docs/next-policy-manifest.json")
REPORT = Path("docs/next-policy.json")
MAIA = Path("data/v62/maia")
MAIA2 = OUT / "maia2-f2a55e6d616907c092aad73cde7db9fbcb863515/maia2"
MAIA3 = OUT / "maia3-1e13597c42d4858b7cfd7cfdae01e297263364b2/maia3"


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inputs():
    scripts = Path("research/scripts")
    for stem in (
        "next_policy",
        "next_policy_check",
        "next_policy_clock",
        "next_policy_data",
        "next_policy_models",
        "next_policy_verify",
        "maia_v62",
        "replay_v62",
        "rows_v6",
        "sample_v6",
        "sample_v61",
        "search_depth11",
    ):
        yield scripts / f"{stem}.py"
    yield scripts / "next_policy_maia.mjs"
    yield scripts / "maia_v62.mjs"
    yield Path("research/swindlefish/data/extract.py")
    yield Path("research/swindlefish/data/games.py")
    yield Path("docs/next-policy-protocol.md")
    yield Path("uv.lock")
    yield Path("app/node_modules/chess.js/dist/cjs/chess.js")
    yield MAIA / "reference.json"
    for name in ("ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"):
        yield MAIA / "node_modules/onnxruntime-web/dist" / name
    for band in range(1100, 2000, 100):
        yield MAIA / f"maia-{band}.onnx"
    for name in CHECKSUM:
        yield OUT / name
    for name in ("__init__", "main", "utils", "inference"):
        yield MAIA2 / f"{name}.py"
    yield MAIA2 / "configs/maia2-training.yaml"
    for name in ("__init__", "models", "model_registry", "dataset", "utils", "uci"):
        yield MAIA3 / f"{name}.py"
    for window in range(8):
        yield Path(f"data/v6/windows/2026-09-{window}.zst")
        yield Path(f"data/v6/windows/2026-10-{window}.zst")
        yield Path(f"data/v61/windows/2026-11-{window}.zst")
        yield Path(f"data/v6/mistakes/test-2026-10-{window}.jsonl")
    yield NOV / "manifest.json"
    yield OUT / "inputs.json"
    yield OUT / "checks.json"
    for split in SPLITS:
        yield OUT / f"{split}.jsonl"
        models = ("maia3",) if split == "september" else (*USE, "blind", "control", "own", "both")
        for model in models:
            yield OUT / f"{split}-{model}.npz"


def snapshot():
    files = {str(path): sha(path) for path in inputs()}
    # The grading roster runs consecutively from 0384 through 2383.
    searches = "".join(sha(NOV / f"{i:04}.json") for i in range(384, 2384))
    files["november_searches_0384_2383"] = hashlib.sha256(searches.encode()).hexdigest()
    return files


def verify_inputs():
    frozen = json.loads(MANIFEST.read_bytes())
    expected = frozen["inputs"]
    current = snapshot()
    for name in expected.keys() | current.keys():
        if current.get(name) != expected.get(name):
            raise ValueError(f"Study input changed: {name}")
    return frozen["report"]


def verify_report(expected, content):
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError("Aggregate results differ from the recorded study")


if __name__ == "__main__":
    verify_report(verify_inputs(), REPORT.read_bytes())
    print("Verified policy inputs, predictions, parity checks and results")
