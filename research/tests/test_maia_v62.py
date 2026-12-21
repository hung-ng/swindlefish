"""Check the browser comparison without downloading Maia or running Lc0."""

from __future__ import annotations

import sys
from pathlib import Path

import chess
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from maia_v62 import SPECIAL, inputs
from score_maia_v62 import matched, parity, quality

POLICY = {"e2e4": 0.6, "a2a4": 0.4}
ROWS = [
    dict(fen="position", elo=1250, played="a2a4", policy=POLICY),
    dict(fen="other", elo=1500, played="e2e4", policy=POLICY),
    dict(fen="fixture", elo=1500, played=None, policy=POLICY),
]
RESULTS = [
    dict(id=0, band=1200, policy={"e2e4": 0.3, "a2a4": 0.7}),
    dict(id=0, band=1500, policy=POLICY),
    dict(id=1, band=1500, policy=POLICY),
    dict(id=2, band=1500, policy=POLICY),
]


def test_no_targets_reach_browser_and_special_boards_have_moves():
    assert inputs(ROWS) == [dict(fen=r["fen"], elo=r["elo"]) for r in ROWS]
    for fen in SPECIAL:
        board = chess.Board(fen)
        assert board.is_valid() and board.legal_moves.count() > 0


def test_paired_scores_reuse_1500_prediction_and_exclude_fixtures():
    predictions = matched(ROWS, list(reversed(RESULTS)))
    stats = quality(ROWS, predictions)
    assert stats["games"] == 2
    assert stats["fixed"][0] == 0.5
    assert stats["nearest"][0] == 1.0
    assert stats["delta"][1] < 0 and stats["delta"][2] < 0
    check = parity([(predictions[0, 1200], POLICY)])
    assert check["top_matches"] == 0
    assert check["mean_tv"] == pytest.approx(0.3)


@pytest.mark.parametrize(
    ("results", "error"),
    [
        (RESULTS[:-1], "Missing"),
        (RESULTS + [RESULTS[0]], "repeated"),
        ([RESULTS[0] | dict(band=1300), *RESULTS[1:]], "Unexpected"),
        ([RESULTS[0] | dict(policy={"e2e4": 1.0}), *RESULTS[1:]], "legal moves"),
        ([RESULTS[0] | dict(policy={"a2a4": -1, "e2e4": 2}), *RESULTS[1:]], "Invalid"),
        ([RESULTS[0] | dict(policy={"a2a4": 0.1, "e2e4": 0.1}), *RESULTS[1:]], "Invalid"),
    ],
)
def test_bad_pairs_are_rejected(results, error):
    with pytest.raises(ValueError, match=error):
        matched(ROWS, results)
