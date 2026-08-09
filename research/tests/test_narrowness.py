from __future__ import annotations

import json

import chess
import pytest

from swindlefish.engines.stockfish import Score
from swindlefish.narrowness import (
    SearchIdentity,
    count_holding_moves,
    load_checkpoint,
    validate_pilot_report,
    validate_resume,
    write_search_manifest,
)

MOVES = [
    chess.Move.from_uci("e2e4"),
    chess.Move.from_uci("d2d4"),
    chess.Move.from_uci("g1f3"),
    chess.Move.from_uci("c2c4"),
]


def test_count_holding_moves_uses_side_to_move_150cp_threshold():
    candidates = [
        (MOVES[0], Score.from_cp(300)),
        (MOVES[1], Score.from_cp(150)),
        (MOVES[2], Score.from_cp(149)),
        (MOVES[3], Score.from_mate(3)),
    ]
    assert count_holding_moves(candidates) == 3


def test_losing_mate_does_not_count_as_holding():
    candidates = [(MOVES[0], Score.from_mate(-2))]
    assert count_holding_moves(candidates) == 0


def test_resume_accepts_an_identical_search_identity(tmp_path):
    path = tmp_path / "manifest.json"
    identity = SearchIdentity(input_sha256="abc", depth=12, multipv=20)
    write_search_manifest(path, identity)
    validate_resume(path, identity)


def test_resume_rejects_changed_depth(tmp_path):
    path = tmp_path / "manifest.json"
    write_search_manifest(path, SearchIdentity(input_sha256="abc", depth=12, multipv=20))
    with pytest.raises(ValueError, match="search identity"):
        validate_resume(path, SearchIdentity(input_sha256="abc", depth=13, multipv=20))


def test_resume_rejects_changed_input(tmp_path):
    path = tmp_path / "manifest.json"
    write_search_manifest(path, SearchIdentity(input_sha256="abc", depth=12, multipv=20))
    with pytest.raises(ValueError, match="search identity"):
        validate_resume(path, SearchIdentity(input_sha256="def", depth=12, multipv=20))


def test_checkpoint_rejects_duplicate_sample_ids(tmp_path):
    path = tmp_path / "search.jsonl"
    row = {"sample_row_id": 7, "k": 3, "candidate_count": 20, "error": None}
    path.write_text(json.dumps(row) + "\n" + json.dumps(row) + "\n")
    with pytest.raises(ValueError, match="duplicate"):
        load_checkpoint(path)


def test_checkpoint_preserves_explicit_errors(tmp_path):
    path = tmp_path / "search.jsonl"
    row = {
        "sample_row_id": 7,
        "k": None,
        "candidate_count": None,
        "error": "RuntimeError: engine stopped",
    }
    path.write_text(json.dumps(row) + "\n")
    assert load_checkpoint(path) == {7: row}


def test_pilot_report_accepts_a_pass_from_the_same_search(tmp_path):
    path = tmp_path / "pilot.json"
    identity = SearchIdentity(input_sha256="abc", depth=12, multipv=20)
    path.write_text(
        json.dumps(
            {
                "pilot_passed": True,
                "sample_sha256": "abc",
                "search_identity": {
                    "input_sha256": "abc",
                    "depth": 12,
                    "multipv": 20,
                    "engine": identity.engine,
                    "hold_threshold_cp": identity.hold_threshold_cp,
                },
            }
        )
    )

    validate_pilot_report(path, identity)


def test_pilot_report_rejects_a_failed_gate(tmp_path):
    path = tmp_path / "pilot.json"
    identity = SearchIdentity(input_sha256="abc", depth=12, multipv=20)
    path.write_text(json.dumps({"pilot_passed": False}))

    with pytest.raises(ValueError, match="pilot gate did not pass"):
        validate_pilot_report(path, identity)


def test_pilot_report_rejects_a_different_search_identity(tmp_path):
    path = tmp_path / "pilot.json"
    identity = SearchIdentity(input_sha256="abc", depth=12, multipv=20)
    path.write_text(
        json.dumps(
            {
                "pilot_passed": True,
                "sample_sha256": "abc",
                "search_identity": {
                    "input_sha256": "abc",
                    "depth": 12,
                    "multipv": 20,
                    "engine": identity.engine,
                    "hold_threshold_cp": 200,
                },
            }
        )
    )

    with pytest.raises(ValueError, match="pilot search identity"):
        validate_pilot_report(path, identity)
