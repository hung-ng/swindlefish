"""Whole-game records and history features (curve v4).

The leakage test is the important one: a history feature that reads move `i` or
later would score the game's own future and inflate every metric.
"""

from __future__ import annotations

import copy
import math

import pytest

from swindlefish.data.extract import extract_positions
from swindlefish.data.games import extract_game, parse_clock, parse_time_control
from swindlefish.winprob.history import (
    FEATURE_NAMES,
    eligible_plies,
    game_rows,
    sample_plies,
)

GAME = """[Event "Rated Blitz game"]
[Site "https://lichess.org/abcdefgh"]
[Result "0-1"]
[WhiteElo "1810"]
[BlackElo "1795"]
[WhiteTitle "FM"]
[TimeControl "180+2"]
[Termination "Normal"]

1. e4 { [%eval 0.2] [%clk 0:03:00] } 1... e5 { [%eval 0.25] [%clk 0:02:58] } \
2. Nf3 { [%eval 0.2] [%clk 0:02:55] } 2... Nc6 { [%eval 0.3] [%clk 0:02:50] } \
3. Bc4 { [%eval 0.1] [%clk 0:02:40] } 3... Nf6 { [%clk 0:02:47] } \
4. Ng5 { [%eval 0.4] [%clk 0:02:30] } 4... d5 { [%eval 0.5] [%clk 0:02:30] } \
5. exd5 { [%eval 0.3] [%clk 0:02:31] } 5... Nxd5 { [%eval #4] [%clk 0:02:10] } \
6. Nxf7 { [%eval -2.1] [%clk 0:02:00] } 6... Kxf7 { [%eval 3.0] [%clk 0:02:05] } 0-1
"""


def _row_dict(game_text: str) -> dict:
    record = extract_game(game_text)
    assert record is not None
    return {
        "eval_cp": record.eval_cp,
        "mate_in": record.mate_in,
        "clock": record.clock,
        "material": record.material,
        "legal_moves": record.legal_moves,
        "in_check": record.in_check,
        "base_seconds": record.base_seconds,
        "increment": record.increment,
        "white_elo": record.white_elo,
        "black_elo": record.black_elo,
        "white_score": record.white_score,
        "white_title": record.white_title,
        "black_title": record.black_title,
    }


def test_rows_match_extract_positions():
    game = _row_dict(GAME)
    plies = eligible_plies(game["eval_cp"], game["mate_in"])
    rows = game_rows(game, plies)
    expected = extract_positions(GAME)
    assert [r.ply for r in expected] == rows["ply_index"]
    for k, record in enumerate(expected):
        assert rows["eval_scalar"][k] == record.eval_scalar
        assert rows["is_mate"][k] == (1 if record.mate_in is not None else 0)
        assert rows["stm_clock"][k] == record.stm_clock
        assert rows["opp_clock"][k] == record.opp_clock
        assert rows["stm_rating"][k] == record.stm_rating
        assert rows["opp_rating"][k] == record.opp_rating
        assert rows["result"][k] == record.result


def test_no_feature_reads_the_future():
    game = _row_dict(GAME)
    plies = eligible_plies(game["eval_cp"], game["mate_in"])
    baseline = game_rows(game, plies)
    for cut, ply in enumerate(plies):
        future = copy.deepcopy(game)
        for j in range(ply, len(future["eval_cp"])):
            future["eval_cp"][j] = 999 if future["eval_cp"][j] is not None else None
            future["clock"][j] = 1.0
            future["legal_moves"][j] = future["legal_moves"][j] if j == ply else 77
            future["in_check"][j] = future["in_check"][j] if j == ply else True
        rows = game_rows(future, [ply])
        for name in FEATURE_NAMES:
            a, b = rows[name][0], baseline[name][cut]
            assert (math.isnan(a) and math.isnan(b)) or a == b, (ply, name)


def test_side_to_move_point_of_view():
    game = _row_dict(GAME)
    rows = game_rows(game, [2, 3])
    # Ply 2 (White to move): eval after 1...e5 is +0.25 for White.
    assert rows["ev_cp"][0] == 25.0
    # Ply 3 (Black to move): eval after 2.Nf3 is +0.2 for White, -20 for Black.
    assert rows["ev_cp"][1] == -20.0
    # Black's lag-1 eval is the position before 2.Nf3, after 1...e5: -25 for Black.
    assert rows["ev_lag1"][1] == -25.0
    assert rows["stm_titled"] == [1.0, 0.0]
    assert rows["opp_titled"] == [0.0, 1.0]


def test_mate_and_missing_evals():
    game = _row_dict(GAME)
    plies = eligible_plies(game["eval_cp"], game["mate_in"])
    # 3...Nf6 has no eval, so ply 6 (before 4.Ng5) is not a row.
    assert 6 not in plies
    rows = game_rows(game, [10])
    # Ply 10: White to move after 5...Nxd5 {#4}, mate in 4 for White.
    assert rows["eval_scalar"] == [10_000]
    assert rows["mate_sign"] == [1.0] and rows["mate_moves"] == [4.0]
    assert rows["ev_cp"] == [1000.0]


def test_pace_features():
    game = _row_dict(GAME)
    rows = game_rows(game, [4])
    # Ply 4: White to move. White's last move 2.Nf3 went 180 -> 175 with +2: 7s.
    assert rows["stm_last_spent"] == [7.0]
    # White's moves: 1.e4 (180 -> 180, +2: 2s) and 2.Nf3 (7s).
    assert rows["stm_recent_spent"] == [4.5]
    # Black's last move 2...Nc6 went 178 -> 170 with +2: 10s.
    assert rows["opp_last_spent"] == [10.0]


def test_material_counts_follow_side_to_move():
    game = _row_dict(GAME)
    rows = game_rows(game, [11])
    # Ply 11 (Black to move, after 6.Nxf7): Black lost the d- and f-pawns
    # (5.exd5, 6.Nxf7), White the e-pawn (5...Nxd5).
    assert rows["stm_pawns"] == [6.0]
    assert rows["opp_pawns"] == [7.0]
    assert rows["stm_knights"] == [2.0] and rows["opp_knights"] == [2.0]


def test_sampling_is_deterministic_and_bounded():
    plies = list(range(1, 60))
    a = sample_plies(plies, site="x", n=8, seed=0)
    assert a == sample_plies(plies, site="x", n=8, seed=0)
    assert len(a) == 8 and a == sorted(a)
    assert sample_plies(plies[:5], site="x", n=8, seed=0) == plies[:5]


def test_chesscom_clock_and_time_control_parsing():
    assert parse_clock("[%clk 0:02:59.9]") == pytest.approx(179.9)
    assert parse_clock("[%clk 0:03:00]") == 180.0
    assert parse_time_control("180+2") == (180, 2)
    assert parse_time_control("600") == (600, 0)
    assert parse_time_control("1/86400") is None
    assert parse_time_control("-") is None


def test_games_without_clocks_are_dropped():
    assert extract_game(GAME.replace("[%clk 0:02:47]", "")) is None


def test_capture_fast_move_and_volatility_features():
    game = _row_dict(GAME)
    rows = game_rows(game, [11])
    # Ply 11 (before 6...Kxf7): the last capture was 6.Nxf7, move 10.
    assert rows["plies_since_capture"] == [0.0]
    rows = game_rows(game, [4])
    # Ply 4: no capture yet.
    assert rows["plies_since_capture"] == [4.0]
    # White's last two moves took 2s and 7s, so neither was fast.
    assert rows["stm_fast_moves5"] == [0.0]
    assert rows["clock_share"][0] == pytest.approx(175 / (175 + 170))


def test_set_up_positions_are_rejected():
    fen = '[SetUp "1"]\n[FEN "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKB1R w KQkq - 0 1"]\n'
    assert (
        extract_game(GAME.replace('[Termination "Normal"]\n', '[Termination "Normal"]\n' + fen))
        is None
    )
