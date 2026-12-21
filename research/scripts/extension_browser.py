"""Check the three repeated worker runs and publish only timing and memory aggregates."""

import argparse
import json
import math
from pathlib import Path
from statistics import median

from compact_reports import write_report
from extension_pack import VARIANTS as PACKED

VARIANTS = ("maia", "original", *PACKED)
FIELDS = ("cold", "p50", "p95", "bytes")


def summarize(record):
    runs = record["runs"]
    expected = [
        VARIANTS[(j + 2 * i) % len(VARIANTS)] for i in range(3) for j in range(len(VARIANTS))
    ]
    if record.get("error") or not record["isolated"] or [r["variant"] for r in runs] != expected:
        raise ValueError("Incomplete or misordered run")
    models, choices = {}, {}
    for name in VARIANTS:
        data = [r for r in runs if r["variant"] == name]
        picks = {tuple(r["picks"]) for r in data}
        if len(picks) != 1 or len(data[0]["picks"]) != 51:
            raise ValueError("Inconsistent choices")
        if any(not math.isfinite(r[k]) or r[k] <= 0 for r in data for k in FIELDS):
            raise ValueError("Missing measurements")
        if any(r["p50"] > r["p95"] for r in data):
            raise ValueError("Reversed quantiles")
        choices[name] = data[0]["picks"]
        models[name] = {k: round(median(r[k] for r in data), 3) for k in FIELDS}
    return dict(
        models=models,
        runs=[dict(variant=r["variant"], **{k: round(r[k], 3) for k in FIELDS}) for r in runs],
    ), choices


def main(desktop, ios):
    results = {}
    picks = []
    for label, path in [("desktop", desktop), ("ios", ios)]:
        record = json.loads(path.read_text())
        if ("iPhone" in record["ua"]) != (label == "ios"):
            raise ValueError("Wrong user agent")
        results[label], choices = summarize(record)
        picks.append(choices)
    results["differences"] = {
        name: sum(a != b for a, b in zip(picks[0][name], picks[1][name], strict=True))
        for name in VARIANTS
    }
    write_report(Path("docs/extension-browser.json"), results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("desktop", type=Path)
    parser.add_argument("ios", type=Path)
    args = parser.parse_args()
    main(args.desktop, args.ios)
