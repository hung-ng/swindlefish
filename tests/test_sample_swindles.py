"""Tests for leakage-free escape/control position sampling."""

from __future__ import annotations

import sys
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from sample_swindles import classify, matches_regime  # noqa: E402

LOSING_THEN_WON = """[Event "Rated Blitz game"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%eval 0.2] [%clk 0:00:20] } 1... e5 { [%eval -5.2] [%clk 0:01:00] }
2. Nf3 { [%eval -5.1] [%clk 0:00:18] } 2... Nc6 { [%eval -4.8] [%clk 0:00:58] } 1-0
"""

LOSING_THEN_LOST = LOSING_THEN_WON.replace('[Result "1-0"]', '[Result "0-1"]')

NOT_LOSING = LOSING_THEN_WON.replace("[%eval -5.2]", "[%eval -0.2]").replace(
    "[%eval -5.1]", "[%eval -0.1]"
)


def test_labels_player_who_escapes_a_lost_position():
    rows = classify(LOSING_THEN_WON, min_rating=1300, max_rating=1700)
    assert rows
    assert rows[0]["group"] == "escape"


def test_labels_player_who_loses_as_control():
    rows = classify(LOSING_THEN_LOST, min_rating=1300, max_rating=1700)
    assert rows
    assert rows[0]["group"] == "control"


def test_does_not_select_positions_above_losing_threshold():
    assert classify(NOT_LOSING, min_rating=1300, max_rating=1700) == []


def test_uses_pre_move_evaluation_without_future_leakage():
    rows = classify(LOSING_THEN_WON, min_rating=1300, max_rating=1700)
    row = rows[0]
    assert row["played_uci"] == "g1f3"
    assert row["eval_cp"] == -520
    board = chess.Board(row["fen"])
    assert board.fullmove_number == 2
    assert board.turn == chess.WHITE
    assert chess.Move.from_uci(row["played_uci"]) in board.legal_moves


def test_uses_clocks_available_before_the_sampled_move():
    row = classify(LOSING_THEN_WON, min_rating=1300, max_rating=1700)[0]
    assert row["stm_clock"] == 20.0
    assert row["opp_clock"] == 60.0


def test_filters_out_of_range_ratings():
    assert classify(LOSING_THEN_WON, min_rating=1600, max_rating=1700) == []


def test_regime_filter_can_oversample_scrambles():
    row = {"pressure": 0.05, "stm_clock": 5.0}
    assert matches_regime(row, "secondary")
    assert not matches_regime(row, "primary")
    assert matches_regime(row, "all")
