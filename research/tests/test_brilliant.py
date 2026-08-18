from argparse import Namespace
from dataclasses import asdict, replace
from types import SimpleNamespace

import chess
import pytest

import scripts.audit_brilliant_labels as audit
from scripts.audit_brilliant_labels import (
    _model_identity,
    accepted_sacrifice_pawns,
    maximum_reply_concession_pawns,
    replay_eligible_game,
    run,
)
from swindlefish.brilliant import BrilliantAuditConfig, evaluate_gate


def test_audit_configuration_is_preregistered():
    config = BrilliantAuditConfig()
    assert asdict(config) == {
        "source_month": "2025-07",
        "seed": 20260811,
        "source_positions": 4_000_000,
        "corpus_moves": 50_000,
        "flag_sample": 100,
        "product_depth": 12,
        "product_multipv": 20,
        "validation_depth": 18,
        "max_frequency": 0.03,
        "min_precision": 0.90,
    }


def test_insufficient_flags_is_inconclusive():
    result = evaluate_gate(total_moves=50_000, flagged=80, validated=78)
    assert result.frequency_passed is True
    assert result.precision_passed is False
    assert result.precision_status == "inconclusive"
    assert result.enabled is False


def test_both_gates_must_pass():
    assert evaluate_gate(50_000, 100, 90).enabled is True
    assert evaluate_gate(3_000, 100, 95).enabled is False
    assert evaluate_gate(50_000, 100, 89).enabled is False


def test_frequency_boundary_is_strict():
    result = evaluate_gate(total_moves=10_000, flagged=300, validated=100)
    assert result.frequency == 0.03
    assert result.frequency_passed is False
    assert result.enabled is False


def test_replay_records_both_pre_move_clocks_and_complete_fens():
    pgn = """[Event "Audit"]
[Site "https://lichess.org/audit1"]
[White "A"]
[Black "B"]
[WhiteElo "1800"]
[BlackElo "1700"]
[Result "1-0"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:55] } e5 { [%clk 0:02:50] } 2. Nf3 1-0
"""
    rows = replay_eligible_game(pgn, rank=42)
    assert len(rows) == 3
    assert (rows[0].white_clock, rows[0].black_clock) == (180, 180)
    assert (rows[1].white_clock, rows[1].black_clock) == (175, 180)
    assert (rows[2].white_clock, rows[2].black_clock) == (175, 170)
    assert rows[0].actual_uci == "e2e4"
    assert chess.Board(rows[0].fen_after).piece_at(chess.E4) is not None


def test_replay_matches_browser_berserk_clocks_and_increment():
    pgn = """[Event "Audit"]
[Site "https://lichess.org/audit-berserk"]
[White "A"]
[Black "B"]
[WhiteElo "1800"]
[BlackElo "1700"]
[WhiteBerserk "true"]
[Result "1-0"]
[TimeControl "180+2"]

1. e4 { [%clk 0:01:25] } e5 { [%clk 0:02:55] } 2. Nf3 1-0
"""
    rows = replay_eligible_game(pgn, rank=42)
    assert (rows[0].white_clock, rows[0].black_clock) == (90, 180)
    assert (rows[1].white_clock, rows[1].black_clock) == (85, 180)
    assert rows[0].increment == 0


def test_accepted_sacrifice_uses_the_engine_reply():
    fen = "8/8/8/8/6k1/5p2/4Q3/4K3 w - - 0 1"
    pv = tuple(chess.Move.from_uci(move) for move in ("e2f3", "g4f3"))
    assert accepted_sacrifice_pawns(fen, "e2f3", pv) == 8
    assert accepted_sacrifice_pawns(fen, "e2e3", pv) is None


def test_reply_concession_bound_rejects_moves_that_cannot_be_sacrifices():
    fen = "8/8/8/8/6k1/5p2/4Q3/4K3 w - - 0 1"
    assert maximum_reply_concession_pawns(fen, "e2f3") == 8
    assert maximum_reply_concession_pawns(chess.STARTING_FEN, "e2e4") == 0


def test_reply_concession_bound_uses_the_black_movers_point_of_view():
    fen = "4k3/4q3/5P2/6K1/8/8/8/8 b - - 0 1"
    pv = tuple(chess.Move.from_uci(move) for move in ("e7f6", "g5f6"))
    assert accepted_sacrifice_pawns(fen, "e7f6", pv) == 8
    assert maximum_reply_concession_pawns(fen, "e7f6") == 8


def test_model_identity_refuses_browser_model_drift(tmp_path):
    fit = tmp_path / "fit.json"
    goldens = tmp_path / "goldens.json"
    fit.write_text('{"coefficients":[1],"intercept":0,"feature_names":["eval"]}')
    goldens.write_text('{"coefficients":[2],"intercept":0}')
    with pytest.raises(RuntimeError, match="does not match"):
        _model_identity(fit, goldens)


def test_runner_refuses_a_different_source_month_before_searching():
    args = Namespace(source="lichess-2025-06.pgn.zst")
    with pytest.raises(RuntimeError, match="2025-07"):
        run(args)


def test_corpus_sampling_ranks_the_complete_source_not_only_the_early_prefix(
    monkeypatch,
):
    games = ["early-high", "early-medium", "late-low"]
    ranks = {"early-high": 100, "early-medium": 90, "late-low": 1}
    seen: list[str] = []

    monkeypatch.setattr(audit, "iter_games", lambda _source: iter(games))
    monkeypatch.setattr(audit, "stable_game_rank", lambda game, _seed: ranks[game])

    def replay(game, rank):
        seen.append(game)
        return [SimpleNamespace(game_rank=rank, ply=ply) for ply in range(3)]

    monkeypatch.setattr(audit, "replay_eligible_game", replay)
    config = replace(BrilliantAuditConfig(), source_positions=9, corpus_moves=4)

    selected = audit.sample_corpus("held-out-2025-07.pgn", config)

    assert seen == games
    assert {row.game_rank for row in selected} == {1, 90}


def test_corpus_sampling_rejects_a_source_shorter_than_the_fixed_window(monkeypatch):
    games = ["first", "second"]
    monkeypatch.setattr(audit, "iter_games", lambda _source: iter(games))
    monkeypatch.setattr(audit, "stable_game_rank", lambda game, _seed: games.index(game))
    monkeypatch.setattr(
        audit,
        "replay_eligible_game",
        lambda _game, rank: [SimpleNamespace(game_rank=rank, ply=ply) for ply in range(3)],
    )
    config = replace(BrilliantAuditConfig(), source_positions=9, corpus_moves=4)

    with pytest.raises(RuntimeError, match=r"scanning 6.*needs 9"):
        audit.sample_corpus("held-out-2025-07.pgn", config)


def test_audit_records_and_requires_the_actual_stockfish_18_identity(monkeypatch):
    class FakeEngine:
        identity = "Stockfish 18"

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    monkeypatch.setattr(audit, "StockfishEngine", lambda _command: FakeEngine())
    assert audit.require_engine_identity("custom-stockfish") == "Stockfish 18"

    FakeEngine.identity = "Stockfish 17"
    with pytest.raises(RuntimeError, match="Stockfish 18"):
        audit.require_engine_identity("custom-stockfish")
