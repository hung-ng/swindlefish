"""Tests for leakage-free escape/control position sampling."""

from __future__ import annotations

import sys
from pathlib import Path

import chess

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from sample_swindles import (  # noqa: E402
    CLOCK_DIMENSION,
    CLOCK_TOLERANCE_SECONDS,
    SEVERITY_DIMENSION,
    SEVERITY_TOLERANCE_CP,
    classify,
    clock_advantage,
    match_on_severity,
    matches_regime,
)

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


def _row(group: str, eval_cp: float) -> dict:
    return {"group": group, "eval_cp": eval_cp}


class TestMatchOnSeverity:
    def test_groups_come_out_equal_sized(self):
        rows = [_row("escape", -450.0) for _ in range(5)]
        rows += [_row("control", -460.0) for _ in range(3)]
        matched = match_on_severity(rows, limit=100)
        assert sum(r["group"] == "escape" for r in matched) == 3
        assert sum(r["group"] == "control" for r in matched) == 3

    def test_severity_distributions_coincide_after_matching(self):
        # The ADR 003 leak in miniature: controls skew catastrophic, escapes mild.
        rows = [_row("escape", -450.0) for _ in range(10)]
        rows += [_row("control", -450.0) for _ in range(2)]
        rows += [_row("control", -5000.0) for _ in range(10)]
        matched = match_on_severity(rows, limit=100)
        escapes = [r["eval_cp"] for r in matched if r["group"] == "escape"]
        controls = [r["eval_cp"] for r in matched if r["group"] == "control"]
        # The -5000 controls are dropped: no escape is within tolerance of them.
        assert escapes == [-450.0, -450.0]
        assert controls == [-450.0, -450.0]

    def test_a_control_beyond_tolerance_is_never_paired(self):
        rows = [_row("escape", -450.0), _row("control", -5000.0)]
        assert match_on_severity(rows, limit=100) == []

    def test_pairs_stay_within_tolerance(self):
        rows = [_row("escape", -450.0), _row("control", -450.0 - SEVERITY_TOLERANCE_CP)]
        assert len(match_on_severity(rows, limit=100)) == 2

        rows = [
            _row("escape", -450.0),
            _row("control", -450.0 - SEVERITY_TOLERANCE_CP - 1.0),
        ]
        assert match_on_severity(rows, limit=100) == []

    def test_each_control_is_used_at_most_once(self):
        rows = [_row("escape", -450.0) for _ in range(3)]
        rows += [_row("control", -450.0)]
        matched = match_on_severity(rows, limit=100)
        assert sum(r["group"] == "control" for r in matched) == 1
        assert sum(r["group"] == "escape" for r in matched) == 1

    def test_severe_escapes_claim_partners_before_mild_ones(self):
        # One control sits near the deep escape. Processing mildest-first would let a
        # mild escape consume it and strand the scarce severe one.
        rows = [_row("escape", -450.0), _row("escape", -2000.0)]
        rows += [_row("control", -2005.0)]
        matched = match_on_severity(rows, limit=100)
        assert [r["eval_cp"] for r in matched if r["group"] == "escape"] == [-2000.0]

    def test_limit_caps_the_number_of_pairs(self):
        rows = [_row("escape", -450.0) for _ in range(50)]
        rows += [_row("control", -460.0) for _ in range(50)]
        matched = match_on_severity(rows, limit=10)
        assert sum(r["group"] == "escape" for r in matched) == 10
        assert sum(r["group"] == "control" for r in matched) == 10

    def test_pairs_across_the_whole_severity_range(self):
        rows = []
        for cp in (-450.0, -800.0, -1500.0, -5000.0):
            rows += [_row("escape", cp), _row("control", cp)]
        matched = match_on_severity(rows, limit=100)
        assert len(matched) == 8

    def test_empty_input(self):
        assert match_on_severity([], limit=10) == []


def _timed(group: str, eval_cp: float, stm: float, opp: float) -> dict:
    return {"group": group, "eval_cp": eval_cp, "stm_clock": stm, "opp_clock": opp}


BOTH = [SEVERITY_DIMENSION, CLOCK_DIMENSION]


class TestClockMatching:
    """ADR 011's confound: clock advantage separated the groups at AUC 0.808."""

    def test_clock_advantage_is_stm_minus_opp(self):
        assert clock_advantage({"stm_clock": 30.0, "opp_clock": 12.0}) == 18.0

    def test_severity_only_matching_ignores_a_clock_gulf(self):
        # The ADR 007 behaviour, preserved: identical eval, wildly different clocks.
        rows = [
            _timed("escape", -500.0, 60.0, 5.0),
            _timed("control", -500.0, 5.0, 60.0),
        ]
        assert len(match_on_severity(rows, limit=10)) == 2

    def test_both_dimensions_rejects_the_same_pair(self):
        rows = [
            _timed("escape", -500.0, 60.0, 5.0),
            _timed("control", -500.0, 5.0, 60.0),
        ]
        assert match_on_severity(rows, limit=10, dimensions=BOTH) == []

    def test_both_dimensions_accepts_a_pair_close_on_each(self):
        # Clock advantage +10.0 versus +10.5: within the 1s band.
        rows = [
            _timed("escape", -500.0, 40.0, 30.0),
            _timed("control", -510.0, 40.5, 30.0),
        ]
        assert len(match_on_severity(rows, limit=10, dimensions=BOTH)) == 2

    def test_a_pair_within_clock_but_beyond_severity_is_rejected(self):
        rows = [
            _timed("escape", -500.0, 40.0, 30.0),
            _timed("control", -5000.0, 40.5, 30.0),
        ]
        assert match_on_severity(rows, limit=10, dimensions=BOTH) == []

    def test_clock_tolerance_boundary(self):
        near = [
            _timed("escape", -500.0, 40.0, 0.0),
            _timed("control", -500.0, 40.0 - CLOCK_TOLERANCE_SECONDS, 0.0),
        ]
        assert len(match_on_severity(near, limit=10, dimensions=BOTH)) == 2

        far = [
            _timed("escape", -500.0, 40.0, 0.0),
            _timed("control", -500.0, 40.0 - CLOCK_TOLERANCE_SECONDS - 1.0, 0.0),
        ]
        assert match_on_severity(far, limit=10, dimensions=BOTH) == []

    def test_picks_the_control_closest_on_both_dimensions(self):
        # Normalised distance: no dimension should dominate by unit scale. The
        # eval-nearer control is 0.9s off (0.9 normalised); the other is 15cp off
        # (0.6 normalised) and 0.1s off, so it wins on combined distance.
        rows = [
            _timed("escape", -500.0, 40.0, 30.0),
            _timed("control", -502.0, 40.9, 30.0),
            _timed("control", -515.0, 40.1, 30.0),
        ]
        matched = match_on_severity(rows, limit=10, dimensions=BOTH)
        control = next(r for r in matched if r["group"] == "control")
        assert control["eval_cp"] == -515.0

    def test_groups_stay_equal_sized_under_both_dimensions(self):
        rows = [_timed("escape", -500.0, 40.0, 30.0) for _ in range(5)]
        rows += [_timed("control", -505.0, 40.5, 30.0) for _ in range(3)]
        matched = match_on_severity(rows, limit=10, dimensions=BOTH)
        assert sum(r["group"] == "escape" for r in matched) == 3
        assert sum(r["group"] == "control" for r in matched) == 3
