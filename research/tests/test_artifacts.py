"""Verify published measurements and the compact test fixture without private inputs."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/scripts"))

import compact_reports as reports  # noqa: E402


def test_reports_are_compact_and_exclude_frozen_inputs():
    frozen = set()
    for path in (ROOT / "docs").glob("*-freeze.json"):
        frozen.update(json.loads(path.read_bytes())["files"])
    for name in reports.REPORTS:
        path = Path("docs") / name
        assert path.as_posix() not in frozen
        assert reports.reformat(ROOT / path, check=True), name


def test_check_does_not_write_and_formatting_is_stable(tmp_path):
    path = tmp_path / "results.json"
    data = {str(i): {"n": i, "range": [-1e-13, 0.45], "name": 'a "quote"'} for i in range(20)}
    original = json.dumps(data, indent=2)
    path.write_text(original)
    assert not reports.reformat(path, check=True)
    assert path.read_text() == original
    reports.reformat(path, check=False)
    compact = path.read_text()
    assert json.loads(compact) == data
    assert 1 < len(compact.splitlines()) < len(original.splitlines())
    assert reports.reformat(path, check=True)
    reports.write_report(path, data)
    assert path.read_text() == compact


@pytest.mark.parametrize("text", ['{"score":0.123456789012345678901}', '{"n":1,"n":2}', "[NaN]"])
def test_reports_refuse_lossy_or_nonfinite_input(tmp_path, text):
    path = tmp_path / "results.json"
    path.write_text(text)
    with pytest.raises(ValueError):
        reports.reformat(path, check=False)
    assert path.read_text() == text
