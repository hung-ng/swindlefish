"""The shared trap-position filter: determinism and prefix stability.

Plan 011 joins Maia's bait weight to the scorer's rank on `(fen, move)`. If the two
instruments select different pools the join silently shrinks rather than failing, so the
properties that make the join valid are asserted here rather than assumed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from trap_positions import (  # noqa: E402
    MIN_APPARENT_CP,
    MIN_LEGAL_MOVES,
    MIN_PROBE_RANK,
    load_positions,
)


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
