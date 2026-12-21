"""Verify which positions can contribute to fitting and validation."""

import json
import sys
from pathlib import Path

import chess
import chess.engine
import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_history_rows as rows  # noqa: E402
import fit_v4 as fit  # noqa: E402
from score_chesscom import rescore_moves  # noqa: E402


def test_fitting_uses_pregame_players_and_draw_weights_in_both_modes(tmp_path, monkeypatch):
    split = tmp_path / "players.json"
    split.write_text(json.dumps(dict(a="fit", b="test")))
    monkeypatch.setattr(fit, "PLAYER_SPLIT", split)
    f = pl.DataFrame(
        dict(
            site=["a", "b", "c", "d"],
            month=["chesscom"] * 3 + ["2026-01+d12"],
            result=[0.5, 0.0, 0.0, 1.0],
            stm_rating=[1010.0, 1100.0, 1400.0, 1600.0],
        )
    )
    with pytest.raises(ValueError, match="pre-game"):
        fit._prepare(f)
    f = f.with_columns(pregame_ratings=True)
    train = fit._prepare(f)
    assert train["site"].to_list() == ["a", "d"]
    assert fit._prepare(f, "test")["site"].to_list() == ["b", "d"]
    path = tmp_path / "rows.parquet"
    f.write_parquet(path)
    names = ("stm_rating",)
    regular = fit.training_matrices(train, names, 3.0, 4.0)
    streamed = fit.streamed_matrices(str(path), names, 3.0, 4.0)
    for left, right in zip(regular, streamed, strict=True):
        np.testing.assert_array_equal(left, right)
    assert sorted(np.r_[regular[2], regular[5]]) == [1.5, 1.5, 4.0]


@pytest.mark.parametrize("month", ["2026-11", "2026-11+d12", None])
def test_chesscom_cannot_bypass_the_player_split_by_setting_a_month(month):
    f = pl.DataFrame(dict(site=["https://www.chess.com/game/live/123"], month=[month]))
    for prepare in [rows.with_pregame_ratings, fit._prepare]:
        with pytest.raises(ValueError, match="source label"):
            prepare(f)


def test_archive_ratings_replace_both_postgame_values(tmp_path, monkeypatch):
    pre = tmp_path / "pre.json"
    pre.write_text(json.dumps(dict(a=dict(white=1400, black=1500), b=dict(white=1450))))
    monkeypatch.setattr(rows, "PREGAME", pre)
    frame = pl.DataFrame(
        dict(
            site=["a", "b"], month=["chesscom"] * 2, white_elo=[1420, 1470], black_elo=[1480, 1490]
        )
    )
    actual = rows.with_pregame_ratings(frame)
    assert actual.select("site", "white_elo", "black_elo").rows() == [("a", 1400, 1500)]


def test_classical_rescorer_always_starts_a_fresh_game():
    searches = []

    class Fake:
        def analyse(self, board, limit, multipv, game):
            assert limit.depth == 12 and multipv == 1 and not board.move_stack
            searches.append(game)
            return [dict(score=chess.engine.PovScore(chess.engine.Cp(12), board.turn))]

    assert rescore_moves(Fake(), ["e2e4", "e7e5"]) == ([-12, 12], [None, None])
    assert len(set(searches)) == 2
