"""Keep each small measurement together on one line in published JSON reports."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

# Limit rewrites to published aggregates. Manifests and grading inputs are byte-pinned.
REPORTS = (
    "v5-results.json",
    "v6-results.json",
    "v61-results.json",
    "v61-policy-results.json",
    "v62-clock.json",
    "v62-replay.json",
    "depth11-results.json",
)


def compact(value, indent=""):
    """Keep the section structure visible and avoid megabyte-long lines."""
    line = json.dumps(value, separators=(",", ":"), allow_nan=False)
    if len(line) <= 512 or not isinstance(value, (dict, list, tuple)):
        return line
    child = indent + "  "
    if isinstance(value, dict):
        if not all(isinstance(k, str) for k in value):
            raise TypeError("Report sections must have string names")
        parts = [json.dumps(k) + ": " + compact(v, child) for k, v in value.items()]
    else:
        parts = [compact(v, child) for v in value]
    body = ",\n".join(child + part for part in parts)
    return f"{line[0]}\n{body}\n{indent}{line[-1]}"


def _replace(path, data):
    temp = path.with_suffix(".partial")
    temp.write_text(data)
    temp.replace(path)


def write_report(path, value):
    _replace(path, compact(value) + "\n")


def reformat(path, *, check):
    original = path.read_text()
    value = json.loads(original)
    result = compact(value) + "\n"
    if result == original:
        return True
    if check:
        return False

    # Detect duplicate keys and numbers that would lose precision in the float round trip.
    def exact(text):
        return json.loads(text, parse_float=Decimal, object_pairs_hook=tuple)

    if exact(original) != exact(result):
        raise ValueError(f"Compaction would change a value in {path}")
    _replace(path, result)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check", action="store_true", help="Report formatting drift without writing"
    )
    args = parser.parse_args()
    for name in REPORTS:
        path = Path("docs") / name
        if not reformat(path, check=args.check):
            raise SystemExit(f"Run python research/scripts/compact_reports.py to format {path}")


if __name__ == "__main__":
    main()
