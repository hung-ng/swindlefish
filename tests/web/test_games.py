from __future__ import annotations

from web.api.services.games import parse_pgn, parse_time_control

PGN = """[Event "Rated blitz game"]
[Site "https://lichess.org/abcd1234"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1520"]
[BlackElo "1495"]
[TimeControl "300+3"]

1. e4 { [%eval 0.24] [%clk 0:05:00] }
1... e5 { [%eval 0.19] [%clk 0:04:58] }
2. Nf3 { [%eval 0.31] [%clk 0:04:55] } 1-0
"""


def test_parse_time_control() -> None:
    assert parse_time_control("300+3") == (300.0, 3.0)
    assert parse_time_control("600") == (600.0, 0.0)


def test_headers_and_initial_position_are_extracted() -> None:
    game = parse_pgn(PGN, "abcd1234")
    assert game is not None
    assert (game.white, game.black_rating, game.result) == ("alice", 1495, "1-0")
    assert game.positions[0].ply == 0
    assert game.positions[0].played_uci == "e2e4"


def test_clock_and_eval_are_side_to_move_relative_without_lookahead() -> None:
    game = parse_pgn(PGN, "abcd1234")
    assert game is not None
    after_e4 = game.positions[1]
    assert after_e4.stm_clock == 300.0
    assert after_e4.opp_clock == 300.0
    assert after_e4.eval_cp == -24
    after_e5 = game.positions[2]
    assert after_e5.stm_clock == 300.0
    assert after_e5.opp_clock == 298.0
    assert after_e5.eval_cp == 19


def test_malformed_pgn_returns_none() -> None:
    assert parse_pgn("not a pgn at all", "id") is None
