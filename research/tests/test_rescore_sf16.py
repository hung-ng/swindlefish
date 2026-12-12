"""Tests for the v3.2 December re-scoring: the parts with a right answer."""

from __future__ import annotations

import sys
from pathlib import Path

import chess.engine
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import rescore_sf16 as rescore  # noqa: E402


class TestScoreToRow:
    def test_centipawns_pass_through(self):
        assert rescore.score_to_row(chess.engine.Cp(37)) == (37, False)
        assert rescore.score_to_row(chess.engine.Cp(-412)) == (-412, False)

    def test_mates_become_plus_or_minus_10000(self):
        assert rescore.score_to_row(chess.engine.Mate(3)) == (10000, True)
        assert rescore.score_to_row(chess.engine.Mate(-2)) == (-10000, True)

    def test_side_to_move_already_mated_is_a_loss(self):
        assert rescore.score_to_row(chess.engine.Mate(0)) == (-10000, True)


class TestSample:
    def _frame(self, n):
        return pl.DataFrame({"game_id": list(range(n)), "ply": [1] * n, "fen": ["x"] * n})

    def test_draws_the_requested_count_deterministically(self):
        frame = self._frame(1000)
        a = rescore.sample_rows(frame, 100, seed=0)
        b = rescore.sample_rows(frame, 100, seed=0)
        assert a.height == 100
        assert a["game_id"].to_list() == b["game_id"].to_list()

    def test_a_small_month_keeps_every_row(self):
        assert rescore.sample_rows(self._frame(50), 100, seed=0).height == 50


class TestApply:
    def test_replaces_eval_and_keeps_the_lichess_value(self):
        frame = pl.DataFrame(
            {"key": ["a", "b"], "eval_cp": [120, -10000], "is_mate": [False, True]}
        )
        evals = {"a": (95, False), "b": (-10000, True)}
        out = rescore.apply_rescore(frame, evals)
        assert out["eval_cp"].to_list() == [95, -10000]
        assert out["is_mate"].to_list() == [False, True]
        assert out["lichess_eval_cp"].to_list() == [120, -10000]
        assert out["lichess_is_mate"].to_list() == [False, True]

    def test_a_missing_evaluation_is_an_error(self):
        frame = pl.DataFrame({"key": ["a"], "eval_cp": [1], "is_mate": [False]})
        with pytest.raises(KeyError):
            rescore.apply_rescore(frame, {})
