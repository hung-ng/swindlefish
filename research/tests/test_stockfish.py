"""Tests for the mate-aware, cached Stockfish wrapper."""

from __future__ import annotations

import json
import shutil

import chess
import pytest

from swindlefish.cache import EvalCache
from swindlefish.data.schema import MATE_CP
from swindlefish.engines.stockfish import (
    DEFAULT_DEPTH,
    PVLine,
    Score,
    StockfishEngine,
    parse_info_line,
    parse_pv_info_line,
)

CP_LINE = (
    "info depth 10 seldepth 13 multipv 2 score cp 687 nodes 8669 nps 1733800 "
    "hashfull 3 tbhits 0 time 5 pv g1f1 g7g6 g2g4 g8g7"
)
MATE_LINE = (
    "info depth 10 seldepth 2 multipv 1 score mate 1 nodes 8669 nps 1733800 "
    "hashfull 3 tbhits 0 time 5 pv e1e8"
)

needs_stockfish = pytest.mark.skipif(
    shutil.which("stockfish") is None, reason="requires stockfish on PATH"
)


class TestScore:
    def test_centipawn_scalar(self):
        assert Score.from_cp(250).scalar == 250

    def test_mate_scalar_is_clamped(self):
        assert Score.from_mate(3).scalar == MATE_CP
        assert Score.from_mate(-3).scalar == -MATE_CP

    def test_negate_flips_scores(self):
        assert Score.from_cp(250).negate().scalar == -250
        assert Score.from_mate(3).negate().scalar == -MATE_CP

    def test_exactly_one_field_is_set(self):
        with pytest.raises(ValueError):
            Score(cp=10, mate=2)
        with pytest.raises(ValueError):
            Score(cp=None, mate=None)


class TestParseInfoLine:
    def test_parses_centipawn_line(self):
        parsed = parse_info_line(CP_LINE)
        assert parsed is not None
        index, score, move = parsed
        assert index == 2
        assert score.cp == 687
        assert move == chess.Move.from_uci("g1f1")

    def test_parses_mate_line(self):
        parsed = parse_info_line(MATE_LINE)
        assert parsed is not None
        assert parsed[1].mate == 1

    def test_ignores_unrelated_lines(self):
        assert parse_info_line("info depth 1 currmove e2e4 currmovenumber 1") is None
        assert parse_info_line("bestmove e2e4") is None

    def test_preserves_the_complete_principal_variation(self):
        parsed = parse_pv_info_line(CP_LINE)
        assert parsed is not None
        assert parsed[2] == tuple(
            chess.Move.from_uci(move) for move in ("g1f1", "g7g6", "g2g4", "g8g7")
        )


class RecordingCache:
    def __init__(self):
        self.lookups: list[str] = []
        self.writes: list[str] = []
        self.engines: list[str] = []

    def get(self, _fen, engine, params):
        self.lookups.append(params)
        self.engines.append(engine)
        return None

    def put(self, _fen, engine, params, _payload):
        self.writes.append(params)
        self.engines.append(engine)


def _bare_engine(identity: str = "Stockfish 18") -> StockfishEngine:
    """A `StockfishEngine` with no process, reporting `identity` as its UCI name."""
    engine = object.__new__(StockfishEngine)
    engine.identity = identity
    return engine


class TestCacheIsKeyedByReportedEngine:
    """Cached results must never cross engine versions.

    The key used to be a hard-coded `stockfish-18`, so a binary upgraded to 19 read
    18's cached rows on a hit and wrote 19's under 18's name on a miss.
    """

    @pytest.mark.parametrize(
        "operation",
        [
            lambda engine: engine._search(chess.Board(), multipv=1, depth=12),
            lambda engine: engine.candidate_lines(chess.Board(), multipv=3, depth=12),
            lambda engine: engine.principal_variation(
                chess.Board(), chess.Move.from_uci("e2e4"), depth=12
            ),
        ],
        ids=["search", "candidate-lines", "searchmove-pv"],
    )
    def test_every_cached_operation_uses_the_reported_identity(self, monkeypatch, operation):
        engine = _bare_engine("Stockfish 19")
        engine.cache = RecordingCache()
        monkeypatch.setattr(engine, "_run_search", lambda *_args, **_kwargs: [])
        monkeypatch.setattr(engine, "_run_pv_search", lambda *_args, **_kwargs: [])

        operation(engine)

        assert engine.cache.engines
        assert set(engine.cache.engines) == {"stockfish-19"}

    def test_stockfish_18_keeps_its_existing_cache_rows(self):
        # Every row in the August caches is keyed `stockfish-18`; that binary must
        # still find them.
        assert _bare_engine("Stockfish 18").cache_engine == "stockfish-18"

    def test_a_dev_build_does_not_collide_with_a_release(self):
        assert _bare_engine("Stockfish dev-20261001-abc123").cache_engine == (
            "stockfish-dev-20261001-abc123"
        )


def test_candidates_keep_the_original_pair_shape(monkeypatch):
    engine = object.__new__(StockfishEngine)
    line = PVLine(
        move=chess.Move.from_uci("e2e4"),
        score=Score.from_cp(20),
        pv=(chess.Move.from_uci("e2e4"), chess.Move.from_uci("e7e5")),
    )
    monkeypatch.setattr(engine, "candidate_lines", lambda *_args, **_kwargs: [line])
    assert engine.candidates(chess.Board()) == [(line.move, line.score)]


def test_candidate_lines_use_a_distinct_cache_operation(monkeypatch):
    engine = _bare_engine()
    cache = RecordingCache()
    engine.cache = cache
    monkeypatch.setattr(engine, "_run_pv_search", lambda *_args, **_kwargs: [])
    engine.candidate_lines(chess.Board(), multipv=3, depth=12)
    assert json.loads(cache.lookups[0]) == {
        "depth": 12,
        "multipv": 3,
        "op": "candidate-lines-reset-v1",
    }


def test_reset_state_search_does_not_reuse_legacy_search_rows(monkeypatch):
    engine = _bare_engine()
    cache = RecordingCache()
    engine.cache = cache
    monkeypatch.setattr(engine, "_run_search", lambda *_args, **_kwargs: [])
    engine._search(chess.Board(), multipv=1, depth=12)
    assert json.loads(cache.lookups[0]) == {
        "depth": 12,
        "multipv": 1,
        "op": "search-reset-v1",
    }


def test_searchmove_pv_identity_includes_move_and_depth(monkeypatch):
    engine = _bare_engine()
    cache = RecordingCache()
    engine.cache = cache
    monkeypatch.setattr(engine, "_run_pv_search", lambda *_args, **_kwargs: [])
    board = chess.Board()
    move = chess.Move.from_uci("e2e4")
    engine.principal_variation(board, move, depth=12)
    engine.principal_variation(board, move, depth=18)
    identities = [json.loads(params) for params in cache.lookups]
    assert identities == [
        {"depth": 12, "move": "e2e4", "multipv": 1, "op": "searchmove-pv-reset-v1"},
        {"depth": 18, "move": "e2e4", "multipv": 1, "op": "searchmove-pv-reset-v1"},
    ]


def test_pv_search_resets_engine_state_before_each_position(monkeypatch):
    engine = object.__new__(StockfishEngine)
    sent: list[str] = []
    monkeypatch.setattr(engine, "set_option", lambda name, value: sent.append(f"{name}={value}"))
    monkeypatch.setattr(engine, "ready", lambda: sent.append("ready"))
    monkeypatch.setattr(engine, "send", sent.append)
    monkeypatch.setattr(
        engine,
        "read_until",
        lambda _token: [CP_LINE, "bestmove g1f1"],
    )

    engine._run_pv_search(chess.Board(), multipv=2, depth=10)

    assert sent == [
        "MultiPV=2",
        "ucinewgame",
        "ready",
        f"position fen {chess.Board().fen()}",
        "go depth 10",
    ]


def test_search_restarts_once_after_engine_failure(monkeypatch):
    engine = object.__new__(StockfishEngine)
    engine.cache = None
    attempts = 0
    restarts = 0
    expected = [(chess.Move.from_uci("e2e4"), Score.from_cp(20))]

    def flaky_search(board, multipv, depth):
        nonlocal attempts
        del board, multipv, depth
        attempts += 1
        if attempts == 1:
            raise TimeoutError("engine stopped")
        return expected

    def restart():
        nonlocal restarts
        restarts += 1

    monkeypatch.setattr(engine, "_run_search", flaky_search)
    monkeypatch.setattr(engine, "restart", restart)
    assert engine._search(chess.Board(), multipv=1, depth=8) == expected
    assert (attempts, restarts) == (2, 1)


@needs_stockfish
class TestAgainstRealEngine:
    def test_evaluate_start_position_is_near_equal(self):
        with StockfishEngine() as engine:
            score = engine.evaluate(chess.Board(), depth=DEFAULT_DEPTH)
        assert score.cp is not None
        assert abs(score.cp) < 200

    def test_evaluate_finds_mate(self):
        board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
        with StockfishEngine() as engine:
            score = engine.evaluate(board, depth=6)
        assert score.mate is not None

    def test_terminal_checkmate_is_negative_for_side_to_move(self):
        board = chess.Board("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
        with StockfishEngine() as engine:
            assert engine.evaluate(board).scalar == -MATE_CP

    def test_candidates_returns_requested_count_in_engine_order(self):
        with StockfishEngine() as engine:
            candidates = engine.candidates(chess.Board(), multipv=5, depth=8)
        assert len(candidates) == 5
        assert all(move in chess.Board().legal_moves for move, _ in candidates)
        scalars = [score.scalar for _, score in candidates]
        assert scalars == sorted(scalars, reverse=True)

    def test_candidates_caps_at_legal_move_count(self):
        board = chess.Board("7k/8/8/8/8/8/5Q2/6RK b - - 0 1")
        with StockfishEngine() as engine:
            candidates = engine.candidates(board, multipv=5, depth=6)
        assert len(candidates) == len(list(board.legal_moves))

    def test_evaluation_cache_avoids_second_search(self, tmp_path):
        with EvalCache(tmp_path / "c.sqlite") as cache, StockfishEngine(cache=cache) as engine:
            engine.evaluate(chess.Board(), depth=8)
            engine.evaluate(chess.Board(), depth=8)
            assert cache.hits == 1

    def test_candidate_cache_avoids_second_search(self, tmp_path):
        with EvalCache(tmp_path / "c.sqlite") as cache, StockfishEngine(cache=cache) as engine:
            first = engine.candidates(chess.Board(), multipv=3, depth=8)
            second = engine.candidates(chess.Board(), multipv=3, depth=8)
            assert second == first
            assert cache.hits == 1
