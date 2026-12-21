"""Bundle aggregate evidence after checking the exported model fingerprints."""

from __future__ import annotations

import json
from pathlib import Path

from compact_reports import write_report
from december_v5 import verify
from fit_classical_v6 import LOCK
from fit_mistake import OUTPUT
from fit_v6 import OUT
from sample_v6 import ROOT


def main():
    files = {
        "forecast": "results",
        "training_comparison": "scale-results",
        "native_mistakes": "mistake-results",
        "evaluator_check": "wasm-results",
        "classical_forecast": "classical-results",
        "app_mistakes": "classical-risk-results",
        "parser_audit": "audit",
    }
    report = {k: json.loads((ROOT / (name + ".json")).read_text()) for k, name in files.items()}
    lock = json.loads(LOCK.read_text())
    verify(lock)
    verify({"files": lock["controls"]})
    if report["forecast"]["fit"]["sha256"] != lock["files"][str(OUT)]:
        raise ValueError("Stale score measurements")
    if report["app_mistakes"]["sha256"] != lock["files"][str(OUTPUT)]:
        raise ValueError("Stale mistake measurements")
    write_report(Path("docs/v6-results.json"), report)


if __name__ == "__main__":
    main()
