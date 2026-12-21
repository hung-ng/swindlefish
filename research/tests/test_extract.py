"""Tests for PGN -> PositionRecord extraction.

The POV tests are the important ones. Lichess annotates from White's perspective
and the schema mandates side-to-move, so a sign error here would silently corrupt
the entire fitting dataset while leaving every downstream test green.
"""

from __future__ import annotations

from dataclasses import replace

import chess

from swindlefish.data import extract as extract_module
from swindlefish.data.extract import (
    _base_time_seconds,
    _parse_clock,
    _parse_eval,
    extract_positions,
    ineligible_reason,
    parse_headers,
)

GAME = """[Event "Rated Blitz game"]
[Site "https://lichess.org/M3bsioop"]
[Result "0-1"]
[WhiteElo "2259"]
[BlackElo "2257"]
[TimeControl "180+2"]
[Termination "Normal"]

1. d4 { [%eval 0.17] [%clk 0:03:00] } 1... d5 { [%eval 0.24] [%clk 0:02:58] } \
2. Nc3 { [%eval -0.07] [%clk 0:02:55] } 2... Nf6 { [%eval 0.0] [%clk 0:02:50] } 0-1
"""

UNRATED_GAME = """[Event "Rated Blitz game"]
[Result "1-0"]
[WhiteElo "?"]
[BlackElo "1500"]
[TimeControl "180+0"]
[Termination "Normal"]

1. e4 { [%eval 0.2] [%clk 0:03:00] } 1-0
"""

MATE_GAME = """[Event "Rated Blitz game"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]
[Termination "Normal"]

1. e4 { [%eval #3] [%clk 0:03:00] } 1... e5 { [%eval #-2] [%clk 0:02:58] } \
2. Nf3 { [%eval 0.3] [%clk 0:02:57] } 1-0
"""


def test_no_comment_does_not_shift_the_player_or_result():
    text = GAME.replace("{ [%eval 0.24] [%clk 0:02:58] }", "")
    fast = extract_positions(text)
    expected = extract_positions(text, include_fen=True)
    assert fast == [replace(row, fen=None, move_uci=None) for row in expected]
    assert [(r.ply, r.eval_cp, r.stm_rating, r.result) for r in fast] == [
        (1, -17, 2257, 1.0),
        (3, 7, 2257, 1.0),
    ]


def test_leading_comment_cannot_replace_a_missing_annotation():
    text = GAME.replace("1. d4", "1. {An introduction} d4")
    text = text.replace("{ [%eval 0.24] [%clk 0:02:58] }", "")
    expected = extract_positions(text, include_fen=True)
    assert expected and expected[0].ply == 1
    assert extract_positions(text) == [replace(row, fen=None, move_uci=None) for row in expected]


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
    # Deliberately assert the corrected alignment. Each row uses the prior move's
    # annotation, so the initial position has no eval and is skipped.
    assert len(records) == 3

    # The eval after 1.d4 describes the position before 1...d5.
    assert [record.ply for record in records] == [1, 2, 3]
    assert records[0].eval_cp == -17
    assert records[1].eval_cp == 24
    assert records[2].eval_cp == 7


def test_extract_flips_result_to_side_to_move_pov():
    records = extract_positions(GAME)
    # Black won ("0-1"), so White-to-move positions score 0 and Black-to-move 1.
    assert records[0].result == 1.0
    assert records[1].result == 0.0
    assert records[2].result == 1.0


def test_extract_assigns_ratings_by_side_to_move():
    records = extract_positions(GAME)
    assert (records[0].stm_rating, records[0].opp_rating) == (2257, 2259)
    assert (records[1].stm_rating, records[1].opp_rating) == (2259, 2257)


def test_extract_uses_clock_before_the_move():
    records = extract_positions(GAME)
    # Ply 1: Black has not moved, so Black still holds the full base time. White's
    # reading after 1.d4 is the opponent clock in force.
    assert records[0].stm_clock == 180.0
    assert records[0].opp_clock == 180.0
    # Ply 2: White's clock is the reading after 1.d4; Black's is after 1...d5.
    assert records[1].stm_clock == 180.0
    assert records[1].opp_clock == 178.0
    # Ply 3: the 0:02:55 reading after 2.Nc3 is now the opponent clock.
    assert records[2].stm_clock == 178.0
    assert records[2].opp_clock == 175.0


def test_extract_flips_mate_to_side_to_move_pov():
    records = extract_positions(MATE_GAME)
    assert [record.ply for record in records] == [1, 2]
    # "#3" follows 1.e4 and describes Black's position: White mates, so Black is
    # mated against and the sign flips.
    assert (records[0].mate_in, records[0].eval_cp) == (-3, None)
    # "#-2" follows 1...e5 and describes White's position: Black mates, and White
    # is to move, so the White-POV sign is kept.
    assert (records[1].mate_in, records[1].eval_cp) == (-2, None)


def test_extract_skips_the_position_after_a_missing_eval():
    gap = GAME.replace("{ [%eval 0.24] [%clk 0:02:58] }", "{ [%clk 0:02:58] }")
    records = extract_positions(gap)
    # Ply 2 would need the eval after 1...d5, which is missing. Ply 3 uses the
    # eval after 2.Nc3 and keeps its own clocks.
    assert [record.ply for record in records] == [1, 3]
    assert records[1].eval_cp == 7
    assert (records[1].stm_clock, records[1].opp_clock) == (178.0, 175.0)


def test_extract_skips_games_without_ratings():
    assert extract_positions(UNRATED_GAME) == []


def test_extract_skips_games_without_eval():
    plain = GAME.replace(" [%eval 0.17]", "").replace(" [%eval 0.24]", "")
    plain = plain.replace(" [%eval -0.07]", "").replace(" [%eval 0.0]", "")
    assert extract_positions(plain) == []


def test_extract_skips_unfinished_games():
    unfinished = GAME.replace('[Result "0-1"]', '[Result "*"]')
    assert extract_positions(unfinished) == []


def test_extract_records_eligible_terminations():
    flagged = GAME.replace('[Termination "Normal"]', '[Termination "Time forfeit"]')
    assert {record.termination for record in extract_positions(GAME)} == {"Normal"}
    assert {record.termination for record in extract_positions(flagged)} == {"Time forfeit"}


def test_extract_skips_ineligible_terminations():
    for termination in ("Abandoned", "Rules infraction", "Unterminated"):
        game = GAME.replace('[Termination "Normal"]', f'[Termination "{termination}"]')
        assert extract_positions(game) == [], termination
    missing = GAME.replace('[Termination "Normal"]\n', "")
    assert extract_positions(missing) == []


def test_ineligible_reason_names_the_first_failing_filter_in_extractor_order():
    def reason(game):
        return ineligible_reason(parse_headers(game))

    bot_and_abandoned = GAME.replace(
        '[Termination "Normal"]', '[Termination "Abandoned"]\n[WhiteTitle "BOT"]'
    )
    assert reason(GAME) is None
    assert reason(GAME.replace('[Result "0-1"]', '[Result "*"]')) == "result"
    assert reason(bot_and_abandoned) == "termination"
    black_bot = GAME.replace('[BlackElo "2257"]', '[BlackElo "2257"]\n[BlackTitle "BOT"]')
    assert reason(black_bot) == "bot"
    assert reason(UNRATED_GAME) == "rating"


def test_extract_skips_bot_games():
    white_bot = GAME.replace('[WhiteElo "2259"]', '[WhiteElo "2259"]\n[WhiteTitle "BOT"]')
    black_bot = GAME.replace('[BlackElo "2257"]', '[BlackElo "2257"]\n[BlackTitle "BOT"]')
    titled = GAME.replace('[WhiteElo "2259"]', '[WhiteElo "2259"]\n[WhiteTitle "GM"]')
    assert extract_positions(white_bot) == []
    assert extract_positions(black_bot) == []
    assert len(extract_positions(titled)) == 3


def test_extract_replay_records_pre_move_fen_and_uci():
    records = extract_positions(GAME, include_fen=True)
    board = chess.Board()
    board.push_uci("d2d4")
    expected_fens = []
    for move in ("d7d5", "b1c3", "g8f6"):
        expected_fens.append(board.fen())
        board.push_uci(move)
    assert [record.fen for record in records] == expected_fens
    assert [record.move_uci for record in records] == ["d7d5", "b1c3", "g8f6"]


def test_extract_replay_matches_the_fast_path():
    for game in (GAME, MATE_GAME):
        fast = extract_positions(game)
        replayed = extract_positions(game, include_fen=True)
        assert [replace(record, fen=None, move_uci=None) for record in replayed] == fast
        assert all(record.fen is None and record.move_uci is None for record in fast)


def test_extract_replay_skips_games_without_eval_before_parsing(monkeypatch):
    def fail(_game_text):
        raise AssertionError("replay ran on a game with no evals")

    monkeypatch.setattr(extract_module, "_replay_mainline", fail)
    no_eval = GAME.replace("[%eval 0.17] ", "").replace("[%eval 0.24] ", "")
    no_eval = no_eval.replace("[%eval -0.07] ", "").replace("[%eval 0.0] ", "")
    assert extract_positions(no_eval, include_fen=True) == []


# Lichess dumps from 2026-06 on write a draw offer as its own comment block before the
# annotation block of the same move. 1,485 of 83,000 games in the 2026-06 windows did.
DRAW_OFFER_GAME = GAME.replace(
    "1... d5 { [%eval 0.24] [%clk 0:02:58] }",
    "1... d5 { Black offers draw } { [%eval 0.24] [%clk 0:02:58] }",
)


def test_extract_merges_consecutive_comments_of_one_move():
    records = extract_positions(DRAW_OFFER_GAME)
    expected = extract_positions(GAME)
    assert records == expected
    assert [r.ply for r in records] == [1, 2, 3]


def test_extract_replay_matches_the_fast_path_with_a_draw_offer_comment():
    replayed = extract_positions(DRAW_OFFER_GAME, include_fen=True)
    fast = extract_positions(DRAW_OFFER_GAME)
    assert [replace(r, fen=None, move_uci=None) for r in replayed] == fast
