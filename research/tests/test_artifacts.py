"""Verify published measurements and compact test fixtures without private inputs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import compact_reports as reports
import generate_winprob_goldens as goldens
import pytest

ROOT = Path(__file__).resolve().parents[2]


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


def test_v2_export_matches_the_checked_in_predictions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    reference = json.loads((ROOT / goldens.OUT_PATH).read_bytes())
    goldens.write_v2(reference["coefficients"], reference["intercept"])
    generated = json.loads(goldens.OUT_PATH.read_bytes())
    # Floating point arithmetic can differ in the last few decimal places.
    scores = generated["cases"].pop("expected")
    assert scores == pytest.approx(reference["cases"].pop("expected"), abs=1e-12)
    assert generated == reference


@pytest.fixture
def grading_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    manifest = Path("docs/grading-freeze.json")
    for path in (manifest, goldens.OUT_PATH, goldens.V34_OUT_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes((ROOT / path).read_bytes())
    return json.loads(manifest.read_bytes())["files"]


def test_grading_restore_reconstructs_the_exact_frozen_bytes(grading_files):
    goldens.restore_grading()
    goldens.restore_grading()
    for name, count in (("goldens.json", 9408), ("goldensV34.json", 12375)):
        original = Path("app/src/model") / name
        data = original.read_bytes()
        assert hashlib.sha256(data).hexdigest() == grading_files[original.as_posix()]
        assert len(json.loads(data)["cases"]) == count


@pytest.mark.usefixtures("grading_files")
def test_repeat_export_preserves_frozen_predictions_until_a_refit():
    path = goldens.OUT_PATH
    original = path.read_bytes()
    model = json.loads(original)
    goldens.write_v2(model["coefficients"], model["intercept"])
    assert path.read_bytes() == original

    changed = model["intercept"] + 0.1
    goldens.write_v2(model["coefficients"], changed)
    refit = json.loads(path.read_bytes())
    assert refit["intercept"] == changed
    assert refit["cases"]["expected"] != model["cases"]["expected"]


@pytest.mark.usefixtures("grading_files")
def test_grading_restore_checks_both_files_before_writing():
    original = Path("app/src/model/goldensV34.json")
    original.write_bytes(b"other study")
    with pytest.raises(ValueError, match="Refusing"):
        goldens.restore_grading()
    assert original.read_bytes() == b"other study"
    assert not Path("app/src/model/goldens.json").exists()

    fixture = json.loads(goldens.OUT_PATH.read_bytes())
    fixture["cases"]["expected"][0] = 0
    goldens.OUT_PATH.write_text(json.dumps(fixture))
    with pytest.raises(ValueError, match="differs"):
        goldens.restore_grading()
    assert original.read_bytes() == b"other study"
    assert not Path("app/src/model/goldens.json").exists()
