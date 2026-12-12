"""Tests for the Maia interface.

Split into two groups. The parsing and distribution logic is tested against
synthetic lc0 output so it runs anywhere; the tests that need a real engine and
real weights are marked and skipped when those are absent, since neither is
committed.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import chess
import pytest

from swindlefish.engines.maia import (
    _MOVE_STATS_RE,
    DEFAULT_WEIGHTS_DIR,
    MAIA_RATINGS,
    MaiaEngine,
    MaiaPool,
    nearest_maia_rating,
    reply_distribution,
)

SAMPLE_LINE = (
    "info string e2e4  (322 ) N:       0 (+ 0) (P: 50.22%) (WL:  -.-----) "
    "(D: -.---) (M:  -.-) (Q:  0.04017) (U: 0.87639) (S:  0.91655) (V:  -.----)"
)

NODE_LINE = (
    "info string node  (  20) N:       1 (+ 0) (P:  0.00%) (WL:  0.03821) "
    "(D: 0.038) (M:  0.0) (Q:  0.03821) (V:  0.0402)"
)

_HAS_LC0 = shutil.which("lc0") is not None
_HAS_WEIGHTS = (DEFAULT_WEIGHTS_DIR / "maia-1500.pb.gz").exists()
needs_engine = pytest.mark.skipif(
    not (_HAS_LC0 and _HAS_WEIGHTS),
    reason="requires lc0 on PATH and Maia weights in engines/weights/",
)


class TestMoveStatsParsing:
    def test_extracts_move_and_prior(self):
        match = _MOVE_STATS_RE.match(SAMPLE_LINE)
        assert match is not None
        assert match.group(1) == "e2e4"
        assert float(match.group(2)) == pytest.approx(50.22)

    def test_matches_the_node_summary_line_too(self):
        # It parses, which is why `policy` filters "node" by name rather than by
        # assuming the regex will reject it.
        match = _MOVE_STATS_RE.match(NODE_LINE)
        assert match is not None
        assert match.group(1) == "node"

    def test_ignores_unrelated_info_lines(self):
        assert _MOVE_STATS_RE.match("info depth 1 seldepth 2 score cp 12") is None
        assert _MOVE_STATS_RE.match("bestmove e2e4") is None


def _stats_line(uci: str, percent: float) -> str:
    return f"info string {uci}  (100 ) N:       0 (+ 0) (P: {percent:5.2f}%) (Q:  0.00000)"


# Both sides may castle either way; lc0 writes each castle as king-takes-rook.
CASTLING_FEN = "r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1"


def _scripted_engine(lines: list[str]) -> MaiaEngine:
    """A `MaiaEngine` that answers from `lines` instead of a real lc0 process."""
    engine = MaiaEngine.__new__(MaiaEngine)
    engine.send = lambda command: None  # type: ignore[method-assign]
    engine.read_until = lambda token: [*lines, "bestmove e1h1"]  # type: ignore[method-assign]
    return engine


class TestCastlingKeys:
    """lc0 says `e1h1`; python-chess's legal move for the same castle is `e1g1`.

    The two `Move` objects are unequal, so a policy keyed by lc0's spelling hides
    castling from every caller that looks up a standard move.
    """

    def test_castling_mass_is_reachable_by_the_standard_move(self):
        board = chess.Board(CASTLING_FEN)
        engine = _scripted_engine(
            [_stats_line("e1h1", 60.0), _stats_line("e1a1", 30.0), _stats_line("d2d4", 10.0)]
        )

        policy = engine.policy(board)

        assert policy.get(chess.Move.from_uci("e1g1")) == pytest.approx(0.6)
        assert policy.get(chess.Move.from_uci("e1c1")) == pytest.approx(0.3)

    def test_every_key_is_a_generated_legal_move(self):
        board = chess.Board(CASTLING_FEN)
        engine = _scripted_engine([_stats_line("e1h1", 60.0), _stats_line("d2d4", 40.0)])

        assert set(engine.policy(board)) <= set(board.legal_moves)


class _RecordingEngine(MaiaEngine):
    """A `MaiaEngine` that logs every command and answers like lc0 would."""

    def __init__(self, identity: str = "Lc0 v0.32.1") -> None:  # no process
        self.identity = identity
        self.sent: list[str] = []

    @property
    def is_alive(self) -> bool:
        return True

    def send(self, command: str) -> None:
        self.sent.append(command)

    def read_until(self, token: str) -> list[str]:
        if token == "readyok":
            return ["readyok"]
        return [_stats_line("e2e4", 100.0), "bestmove e2e4"]


class TestResetBetweenPositions:
    """lc0 keeps search state between `position` commands.

    Maia 1500's prior for a position can move by 0.46 when that position's
    grandparent was evaluated just before it in the same process. The Stockfish
    wrapper already sends `ucinewgame` before every search; lc0 needs the same.
    """

    def test_every_position_is_preceded_by_a_reset(self):
        engine = _RecordingEngine()
        engine.policy(chess.Board())
        engine.policy(chess.Board(CASTLING_FEN))

        positions = [i for i, command in enumerate(engine.sent) if command.startswith("position")]
        assert len(positions) == 2
        for index in positions:
            before = engine.sent[:index]
            last_go = max((i for i, c in enumerate(before) if c.startswith("go")), default=-1)
            assert before[last_go + 1 :] == ["ucinewgame", "isready"]


class TestReportedIdentity:
    """Every policy-producing run must be able to say which lc0 produced it."""

    def test_an_unused_pool_has_no_identity(self):
        assert MaiaPool(weights_dir=Path("does/not/matter")).identity is None

    def test_a_used_pool_reports_its_lc0_identity(self):
        pool = MaiaPool(weights_dir=Path("does/not/matter"))
        pool._pool._engines[1500] = _RecordingEngine("Lc0 v0.32.1+git.dirty")
        pool._pool._engines[1900] = _RecordingEngine("Lc0 v0.32.1+git.dirty")

        assert pool.identity == "Lc0 v0.32.1+git.dirty"

    def test_mixed_binaries_are_reported_rather_than_hidden(self):
        pool = MaiaPool(weights_dir=Path("does/not/matter"))
        pool._pool._engines[1500] = _RecordingEngine("Lc0 v0.31.2")
        pool._pool._engines[1900] = _RecordingEngine("Lc0 v0.32.1")

        assert pool.identity == "Lc0 v0.31.2; Lc0 v0.32.1"

    def test_identity_survives_closing_the_pool(self):
        # Scripts write their output after the `with MaiaPool()` block closes it.
        pool = MaiaPool(weights_dir=Path("does/not/matter"))
        engine = _RecordingEngine("Lc0 v0.32.1")
        engine.close = lambda: None  # type: ignore[method-assign]
        pool._pool._engines[1500] = engine
        pool.policy(chess.Board(), 1500)
        pool.close()

        assert pool.identity == "Lc0 v0.32.1"


class TestNearestMaiaRating:
    def test_exact_match_is_itself(self):
        assert nearest_maia_rating(1500) == 1500

    def test_rounds_to_nearest(self):
        assert nearest_maia_rating(1540) == 1500
        assert nearest_maia_rating(1560) == 1600

    def test_clamps_below_and_above_the_shipped_range(self):
        # The censoring that Phase 4 has to reason about rather than hide.
        assert nearest_maia_rating(600) == min(MAIA_RATINGS)
        assert nearest_maia_rating(2800) == max(MAIA_RATINGS)


class TestMaiaPool:
    def test_rejects_ratings_with_no_network(self):
        pool = MaiaPool(weights_dir=Path("does/not/matter"))
        with pytest.raises(ValueError, match="no Maia network"):
            pool.engine(1050)

    def test_missing_weights_explain_how_to_fetch(self, tmp_path):
        pool = MaiaPool(weights_dir=tmp_path)
        with pytest.raises(FileNotFoundError, match="fetch_maia"):
            pool.engine(1500)


@needs_engine
class TestAgainstRealEngine:
    """These exercise the actual lc0 + Maia round trip."""

    def test_policy_is_a_distribution_over_legal_moves(self):
        board = chess.Board()
        with MaiaPool() as pool:
            distribution = pool.policy(board, 1500)
        assert distribution
        assert sum(distribution.values()) == pytest.approx(1.0, abs=1e-6)
        assert all(move in board.legal_moves for move in distribution)

    def test_prefers_sane_openings(self):
        board = chess.Board()
        with MaiaPool() as pool:
            distribution = pool.policy(board, 1500)
        best = max(distribution.items(), key=lambda kv: kv[1])[0]
        assert best.uci() in {"e2e4", "d2d4"}

    def test_ratings_give_different_distributions(self):
        # If these matched, the rating axis would be doing nothing and Phase 4
        # would be measuring noise.
        board = chess.Board()
        with MaiaPool() as pool:
            low = pool.policy(board, 1100)
            high = pool.policy(board, 1900)
        assert low != high

    def test_handles_a_midgame_position(self):
        board = chess.Board("r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3")
        with MaiaPool() as pool:
            distribution = pool.policy(board, 1500)
        assert distribution
        assert all(move in board.legal_moves for move in distribution)

    def test_real_lc0_castling_is_keyed_by_the_standard_move(self):
        # Maia 1500 puts most of its mass on castling here, so a miss is not subtle.
        board = chess.Board(CASTLING_FEN)
        with MaiaPool() as pool:
            distribution = pool.policy(board, 1500)
        castles = {move for move in distribution if board.is_castling(move)}
        assert castles == {chess.Move.from_uci("e1g1"), chess.Move.from_uci("e1c1")}
        assert set(distribution) <= set(board.legal_moves)

    def test_policy_does_not_depend_on_the_previous_position(self):
        # Measured on lc0 0.32.1 without a reset: after the history
        # `root, child, root`, Maia 1500's prior for `grandchild` moves by 0.46
        # against a fresh process. Neither `root, grandchild` nor
        # `child, root, grandchild` reproduces it, so the exact history matters.
        root = chess.Board("r3k2r/4nqb1/pn1p1ppp/2pPpP2/4P3/P3B1NP/1P2BP1K/R2Q2R1 b kq - 0 21")
        child = chess.Board("r3k2r/4nqb1/pn1p1p1p/2pPpPp1/4P3/P3B1NP/1P2BP1K/R2Q2R1 w kq - 0 22")
        grandchild = chess.Board(
            "r3k2r/4nqb1/pn1p1p1p/2pPpPpB/4P3/P3B1NP/1P3P1K/R2Q2R1 b kq - 1 22"
        )
        with MaiaPool() as pool:
            fresh = pool.policy(grandchild, 1500)
        with MaiaPool() as pool:
            for board in (root, child, root):
                pool.policy(board, 1500)
            after_history = pool.policy(grandchild, 1500)

        assert set(after_history) == set(fresh)
        for move, probability in fresh.items():
            assert after_history[move] == pytest.approx(probability, abs=1e-6)

    def test_pool_reports_the_lc0_version(self):
        with MaiaPool() as pool:
            pool.policy(chess.Board(), 1500)
        assert pool.identity is not None
        assert pool.identity.startswith("Lc0 v")

    def test_reply_distribution_floors_and_renormalises(self):
        board = chess.Board()
        distribution = reply_distribution(board, self_elo=1500, oppo_elo=1500, top_k=5)
        assert len(distribution) <= 5
        assert sum(distribution.values()) == pytest.approx(1.0, abs=1e-6)
        # Flooring lifts the tail, so nothing survives below the floor after
        # renormalisation shrinks everything proportionally.
        assert min(distribution.values()) > 0.0

    def test_pool_reuses_processes(self):
        board = chess.Board()
        with MaiaPool() as pool:
            pool.policy(board, 1500)
            first = pool.engine(1500)
            pool.policy(board, 1500)
            assert pool.engine(1500) is first
