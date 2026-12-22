"""The shared trap-position filter: determinism and prefix stability.

Plan 011 joins Maia's bait weight to the scorer's rank on `(fen, move)`. If the two
instruments select different pools the join silently shrinks rather than failing, so the
properties that make the join valid are asserted here rather than assumed.
"""

from __future__ import annotations

import json
from pathlib import Path

import chess

from scripts.move_selection.human_bait_rate import _best_bait
from scripts.move_selection.trap_positions import (
    MIN_APPARENT_CP,
    MIN_LEGAL_MOVES,
    MIN_PROBE_RANK,
    load_positions,
    natural_reply,
)
from swindlefish.engines.stockfish import Score


def test_only_the_human_bait_study_counts_en_passant():
    board = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 2")
    quiet = board.parse_san("Kf2")
    capture = board.parse_san("exd6")

    class Engine:
        def candidates(self, board, multipv, depth):
            return [(quiet, Score.from_cp(50)), (capture, Score.from_cp(-100))][:multipv]

    assert natural_reply(board, Engine(), depth=12) == quiet
    assert _best_bait(board, Engine(), depth=12) == (capture, 150, 50)


def _probe(tmp_path: Path, records: list[dict]) -> Path:
    path = tmp_path / "probe.json"
    path.write_text(json.dumps({"trap_positions": records}))
    return path


def _record(fen: str, move: str = "e2e4", **overrides) -> dict:
    base = {
        "fen": fen,
        "move": move,
        "rank": MIN_PROBE_RANK + 1,
        "legal_moves": MIN_LEGAL_MOVES,
        "apparent_cp": MIN_APPARENT_CP + 1,
        "payoff_cp": 150,
    }
    base.update(overrides)
    return base


def test_a_smaller_limit_is_a_prefix_of_a_larger_one(tmp_path):
    """What makes ADR 015's 120 a valid subset of Plan 011's 188."""
    path = _probe(tmp_path, [_record(f"fen-{i}") for i in range(10)])
    few = load_positions(path, 3, outside_top5=True)
    many = load_positions(path, 8, outside_top5=True)
    assert [r["fen"] for r in few] == [r["fen"] for r in many[:3]]


def test_one_record_per_unique_fen(tmp_path):
    path = _probe(
        tmp_path,
        [_record("same", "a1a2"), _record("same", "b1b2"), _record("other")],
    )
    chosen = load_positions(path, 10, outside_top5=True)
    assert [r["fen"] for r in chosen] == ["same", "other"]
    # The first record for a FEN wins, so selection stays order-deterministic.
    assert chosen[0]["move"] == "a1a2"


def test_filters_forced_mate_and_thin_positions(tmp_path):
    path = _probe(
        tmp_path,
        [
            _record("kept"),
            _record("mate", apparent_cp=MIN_APPARENT_CP),
            _record("thin", legal_moves=MIN_LEGAL_MOVES - 1),
        ],
    )
    assert [r["fen"] for r in load_positions(path, 10, outside_top5=True)] == ["kept"]


def test_outside_top5_flag_controls_rank_filtering(tmp_path):
    path = _probe(
        tmp_path,
        [_record("inside", rank=MIN_PROBE_RANK), _record("outside")],
    )
    assert [r["fen"] for r in load_positions(path, 10, outside_top5=True)] == ["outside"]
    assert [r["fen"] for r in load_positions(path, 10, outside_top5=False)] == [
        "inside",
        "outside",
    ]
