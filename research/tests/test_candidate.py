"""Offline checks for the private study. No model downloads or search required."""

import json
import sys
from pathlib import Path

import chess
import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import candidate_replay as replay
import candidate_sample as sample
import candidate_score as score


def test_decisions_use_only_the_position_before_the_move():
    game = dict(
        moves=["e4", "e5", "Nf3", "Nc6", "Bc4", "Nf6", "d3", "Bc5", "O-O", "O-O"],
        clock=list(range(59, 49, -1)),
        site="example",
        base_seconds=60,
        increment=0,
        white_elo=1800,
        black_elo=1500,
        starts=[60, 60],
    )
    decisions = sample.decisions(game)
    assert len(decisions) == 2
    assert len({r["x"]["ply"] for r in decisions}) == 2
    for row in decisions:
        x = row["x"]
        ply = x["ply"]
        board = chess.Board()
        history = [board.fen()]
        for san in game["moves"][:ply]:
            board.push_san(san)
            history.append(board.fen())
        assert x["history"] == history[-8:]
        assert row["played"] == board.parse_san(game["moves"][ply]).uci()
        assert x["stm"] == (1800 if board.turn else 1500)
        assert x["clock"] == (game["clock"][ply - 2] if ply > 1 else 60)
        assert x["other"] == game["clock"][ply - 1]


def test_no_targets_or_identity_in_replay_input():
    trees = [score.MODEL[k] for k in ("score", "draw", "flag")]
    trees.append(json.loads(score.SHORT.read_text())["tree"])
    fields = {name: 0 for tree in trees for name in tree["features"]}
    fields.update(
        fen=chess.STARTING_FEN,
        eval_scalar=0,
        is_mate=0,
        stm_rating=1450,
        opp_rating=1450,
        played="e2e4",
        site="example",
        flagged=False,
        result=1,
    )
    row = dict(
        x={"history": [chess.STARTING_FEN]}, sf=[], game="secret", played="e2e4", judge=[115, 60]
    )
    data = replay.payload(pl.DataFrame([fields]), [row])
    assert not {"played", "result", "flagged", "site"}.intersection(data["clocks"][0])
    assert data["turns"] == [dict(x=row["x"], sf=[])]


def test_compare_counts_each_game_once_and_parity_rejects_drift():
    group = np.array([0, 0, 1])
    result = score.compare(group, np.array([1.0, 1.0, 0.0]), np.array([0.0, 0.0, 1.0]))
    assert result["trial"] == result["candidate"] == 0.5
    assert result["paired"][0] == 0
    with pytest.raises(ValueError, match="Parity"):
        score.check([0.5], [0.501])
    with pytest.raises(ValueError, match="Parity"):
        score.check([0.5], [np.nan])


def test_normalized_ids_cover_both_lichess_url_formats():
    assert sample.identity("https://lichess.org/abcdefgh/") == sample.identity(
        "https://lichess.org/game/abcdefgh"
    )
    assert sample.identity("https://lichess.org/abcdefgh") != sample.identity(
        "https://lichess.org/Abcdefgh"
    )
