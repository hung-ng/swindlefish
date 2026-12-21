"""Collect aggregate results and check that all three experiments used frozen weights."""

from __future__ import annotations

from pathlib import Path

from combine_v61 import CACHE
from compact_reports import write_report
from fit_v61 import sha
from sample_v61 import ROOT
from validate_v61 import LOCK, PANELS, check_lock, read

DEST = Path("docs/v61-results.json")


def assemble():
    check_lock()
    lock = read(LOCK)
    scores = read(ROOT / "scores.json")
    combined = read(ROOT / "combined.json")
    policy = read(ROOT / "policy" / "holdout.json")
    if scores["selection"] != read(ROOT / "selection.json"):
        raise ValueError("Mismatched score selection")
    if combined["sha256"] != sha(CACHE):
        raise ValueError("Mismatched combination fit")
    if policy["lock"] != read(ROOT / "policy" / "freeze.json") or policy["mode"] != "classical":
        raise ValueError("Mismatched move policy")
    if combined["browser"]["original_to_recalibrated"]["games"] != policy["n"]:
        raise ValueError("Mismatched browser sample")
    for name, count in PANELS.items():
        if scores[name]["against"]["v6"]["games"] != count:
            raise ValueError(f"Incomplete panel {name}")
    return dict(
        freeze=sha(LOCK),
        selected=lock["score"],
        scores=scores,
        combination=combined,
        human=policy,
    )


if __name__ == "__main__":
    report = assemble()
    write_report(DEST, report)
    print(DEST, report["selected"], report["human"]["n"])
