"""Tests for PGN -> PositionRecord extraction.

The POV tests are the important ones. Lichess annotates from White's perspective
and the schema mandates side-to-move, so a sign error here would silently corrupt
the entire fitting dataset while leaving every downstream test green.
"""

from __future__ import annotations

from swindlefish.data.extract import (
    _base_time_seconds,
    _parse_clock,
    _parse_eval,
    extract_positions,
    parse_headers,
)

GAME = """[Event "Rated Blitz game"]
[Site "https://lichess.org/M3bsioop"]
[Result "0-1"]
[WhiteElo "2259"]
[BlackElo "2257"]
[TimeControl "180+2"]

1. d4 { [%eval 0.17] [%clk 0:03:00] } 1... d5 { [%eval 0.24] [%clk 0:02:58] } \
2. Nc3 { [%eval -0.07] [%clk 0:02:55] } 2... Nf6 { [%eval 0.0] [%clk 0:02:50] } 0-1
"""

UNRATED_GAME = """[Event "Rated Blitz game"]
[Result "1-0"]
[WhiteElo "?"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%eval 0.2] [%clk 0:03:00] } 1-0
"""

MATE_GAME = """[Event "Rated Blitz game"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%eval #3] [%clk 0:03:00] } 1... e5 { [%eval #-2] [%clk 0:02:58] } 1-0
"""


def test_parse_headers():
    headers = parse_headers(GAME)
    assert headers["Result"] == "0-1"
    assert headers["WhiteElo"] == "2259"
    assert headers["TimeControl"] == "180+2"


def test_parse_eval_centipawns():
    assert _parse_eval("0.17") == (17, None)
    assert _parse_eval("-2.5") == (-250, None)
    assert _parse_eval("0.0") == (0, None)


def test_parse_eval_mate():
    assert _parse_eval("#3") == (None, 3)
    assert _parse_eval("#-6") == (None, -6)


def test_parse_clock():
    assert _parse_clock("[%clk 0:03:00]") == 180.0
    assert _parse_clock("[%clk 1:00:01]") == 3601.0
    assert _parse_clock("no clock here") is None


def test_base_time_seconds():
    assert _base_time_seconds("180+2") == 180.0
    assert _base_time_seconds("300+0") == 300.0
    assert _base_time_seconds("-") is None


def test_extract_flips_eval_to_side_to_move_pov():
    records = extract_positions(GAME)
    assert len(records) == 4

    # Ply 0 and 2: White to move, eval unchanged from the PGN.
    assert records[0].eval_cp == 17
    assert records[2].eval_cp == -7
    # Ply 1 and 3: Black to move, so White-POV evals are negated.
    assert records[1].eval_cp == -24
    assert records[3].eval_cp == 0


def test_extract_flips_result_to_side_to_move_pov():
    records = extract_positions(GAME)
    # Black won ("0-1"), so White-to-move positions score 0 and Black-to-move 1.
    assert records[0].result == 0.0
    assert records[1].result == 1.0
    assert records[2].result == 0.0
    assert records[3].result == 1.0


def test_extract_assigns_ratings_by_side_to_move():
    records = extract_positions(GAME)
    assert (records[0].stm_rating, records[0].opp_rating) == (2259, 2257)
    assert (records[1].stm_rating, records[1].opp_rating) == (2257, 2259)


def test_extract_uses_clock_before_the_move():
    records = extract_positions(GAME)
    # White's first move is made with the full base time, not the post-move reading.
    assert records[0].stm_clock == 180.0
    # By ply 2 White has spent time: the 0:02:55 reading belongs to a later position,
    # so the clock in force is still the previous one.
    assert records[2].stm_clock == 180.0
    assert records[2].opp_clock == 178.0


def test_extract_flips_mate_to_side_to_move_pov():
    records = extract_positions(MATE_GAME)
    assert (records[0].mate_in, records[0].eval_cp) == (3, None)
    # "#-2" is White-POV; with Black to move it becomes a mate *for* the mover.
    assert (records[1].mate_in, records[1].eval_cp) == (2, None)


def test_extract_skips_games_without_ratings():
    assert extract_positions(UNRATED_GAME) == []


def test_extract_skips_games_without_eval():
    plain = GAME.replace(" [%eval 0.17]", "").replace(" [%eval 0.24]", "")
    plain = plain.replace(" [%eval -0.07]", "").replace(" [%eval 0.0]", "")
    assert extract_positions(plain) == []


def test_extract_skips_unfinished_games():
    unfinished = GAME.replace('[Result "0-1"]', '[Result "*"]')
    assert extract_positions(unfinished) == []
