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
        board = chess.Board(
            "r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3"
        )
        with MaiaPool() as pool:
            distribution = pool.policy(board, 1500)
        assert distribution
        assert all(move in board.legal_moves for move in distribution)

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
