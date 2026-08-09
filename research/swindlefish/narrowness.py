"""Definitions and checkpoint identity for fitted narrowness searches."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import chess

from swindlefish.engines.stockfish import ENGINE_NAME, Score

HOLD_THRESHOLD_CP = 150
SEARCH_DEPTH = 12
SEARCH_MULTIPV = 20


@dataclass(frozen=True, slots=True)
class SearchIdentity:
    """Everything that must remain fixed when resuming a search checkpoint."""

    input_sha256: str
    depth: int
    multipv: int
    engine: str = ENGINE_NAME
    hold_threshold_cp: int = HOLD_THRESHOLD_CP


def count_holding_moves(
    candidates: Sequence[tuple[chess.Move, Score]],
    threshold_cp: int = HOLD_THRESHOLD_CP,
) -> int:
    """Number of engine candidates that retain at least +150cp for the mover."""
    return sum(1 for _move, score in candidates if score.scalar >= threshold_cp)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_search_manifest(path: Path, identity: SearchIdentity) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(identity), indent=2) + "\n")


def validate_resume(path: Path, expected: SearchIdentity) -> None:
    if not path.exists():
        raise ValueError(f"search manifest does not exist: {path}")
    actual = json.loads(path.read_text())
    expected_dict = asdict(expected)
    actual_identity = {key: actual.get(key) for key in expected_dict}
    if actual_identity != expected_dict:
        raise ValueError(
            f"search identity mismatch: expected {expected_dict}, checkpoint has {actual_identity}"
        )


def validate_pilot_report(path: Path, expected: SearchIdentity) -> None:
    """Require a passing pilot produced by this exact sample and search."""
    if not path.exists():
        raise ValueError(f"pilot report does not exist: {path}")
    report = json.loads(path.read_text())
    if not report.get("pilot_passed"):
        raise ValueError("pilot gate did not pass")
    if report.get("sample_sha256") != expected.input_sha256:
        raise ValueError("pilot sample identity does not match")

    expected_dict = asdict(expected)
    reported = report.get("search_identity")
    reported = reported if isinstance(reported, dict) else {}
    actual_identity = {key: reported.get(key) for key in expected_dict}
    if actual_identity != expected_dict:
        raise ValueError(
            "pilot search identity mismatch: "
            f"expected {expected_dict}, report has {actual_identity}"
        )


def load_checkpoint(path: Path) -> dict[int, dict[str, Any]]:
    """Load one result per sample ID, rejecting ambiguous duplicate rows."""
    if not path.exists():
        return {}
    rows: dict[int, dict[str, Any]] = {}
    for line_number, line in enumerate(path.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        row = json.loads(line)
        sample_row_id = int(row["sample_row_id"])
        if sample_row_id in rows:
            raise ValueError(
                f"duplicate sample_row_id {sample_row_id} in {path} at line {line_number}"
            )
        rows[sample_row_id] = row
    return rows


def rewrite_checkpoint(path: Path, rows: dict[int, dict[str, Any]]) -> None:
    """Atomically rewrite a checkpoint, used to remove errors before retrying."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w") as sink:
        for sample_row_id in sorted(rows):
            sink.write(json.dumps(rows[sample_row_id], separators=(",", ":")) + "\n")
    temporary.replace(path)
