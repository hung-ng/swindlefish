from __future__ import annotations

import chess

from swindlefish.data.extract import extract_positions
from swindlefish.data.narrowness_sample import (
    SampledGame,
    nested_prefix,
    replay_sampled_game,
    select_rank_prefix,
    stable_game_rank,
)

GAME_A = """[Event "Rated Blitz game"]
[Site "https://lichess.org/sample-a"]
[Result "0-1"]
[WhiteElo "1500"]
[BlackElo "1520"]
[TimeControl "180+2"]
[Termination "Normal"]

1. d4 { [%eval 0.17] [%clk 0:03:00] } 1... d5 { [%eval 0.24] [%clk 0:02:58] }
2. Nc3 { [%eval -0.07] [%clk 0:02:55] } 2... Nf6 { [%eval 0.0] [%clk 0:02:50] } 0-1
"""

GAME_B = GAME_A.replace("sample-a", "sample-b")


def test_stable_game_rank_is_repeatable_and_seeded():
    assert stable_game_rank(GAME_A, 0) == stable_game_rank(GAME_A, 0)
    assert stable_game_rank(GAME_A, 0) != stable_game_rank(GAME_A, 1)
    assert stable_game_rank(GAME_A, 0) != stable_game_rank(GAME_B, 0)


def test_rank_prefix_keeps_complete_games_until_target():
    games = [
        SampledGame(rank=30, game_text="c", position_count=4),
        SampledGame(rank=10, game_text="a", position_count=6),
        SampledGame(rank=20, game_text="b", position_count=5),
    ]
    selected = select_rank_prefix(games, target_positions=9)
    assert [(g.rank, g.position_count) for g in selected] == [(10, 6), (20, 5)]


def test_pilot_is_a_complete_game_prefix_of_full_sample():
    games = [
        SampledGame(rank=10, game_text="a", position_count=3),
        SampledGame(rank=20, game_text="b", position_count=4),
        SampledGame(rank=30, game_text="c", position_count=6),
    ]
    full = select_rank_prefix(games, target_positions=12)
    pilot = nested_prefix(full, target_positions=5)
    assert sum(g.position_count for g in pilot) >= 5
    assert [(g.rank, g.position_count) for g in pilot] == [(10, 3), (20, 4)]
    assert {g.rank for g in pilot} <= {g.rank for g in full}


def test_replay_aligns_fen_and_existing_extraction():
    records = extract_positions(GAME_A)
    rows = replay_sampled_game(GAME_A, game_id=7, sample_game_rank=11)

    assert len(rows) == len(records) == 3
    after_d4 = chess.Board()
    after_d4.push_uci("d2d4")
    assert rows[0]["fen"] == after_d4.fen()
    assert chess.Board(rows[0]["fen"]).turn == chess.BLACK
    assert chess.Board(rows[1]["fen"]).turn == chess.WHITE
    assert rows[0]["eval_cp"] == records[0].eval_scalar
    assert rows[1]["stm_clock"] == records[1].stm_clock
    assert rows[1]["result"] == records[1].result
    assert [row["sample_row_id"] for row in rows] == list(range(len(rows)))


def test_replay_row_ids_can_start_after_an_existing_game():
    rows = replay_sampled_game(
        GAME_A,
        game_id=7,
        sample_game_rank=11,
        sample_row_id_start=100,
    )
    assert [row["sample_row_id"] for row in rows] == [100, 101, 102]


def test_replay_rejects_an_illegal_pgn_instead_of_guessing():
    broken = GAME_A.replace("2. Nc3", "2. Nc9")
    try:
        replay_sampled_game(broken, game_id=7, sample_game_rank=11)
    except ValueError as exc:
        assert "replay" in str(exc).lower() or "align" in str(exc).lower()
    else:
        raise AssertionError("illegal PGN was accepted")
