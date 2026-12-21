import sys
from pathlib import Path

import chess
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_lines as lines
import next_lines3 as lines3
import next_neural as neural


def test_piece_planes_follow_the_mover():
    board = chess.Board()
    board.push_san("e4")
    left = set(neural.squares(board.fen()))
    right = set(neural.squares(board.mirror().fen()))
    assert left == right and len(left) == 32
    assert 6 * 64 + chess.E5 in left
    assert chess.E2 in left


def test_split_draws_keep_one_unit_of_weight_and_half_point():
    y = np.array([0.0, 0.5, 1.0])
    rows, labels, weights = neural.draw_weights(y)
    np.testing.assert_allclose(np.bincount(rows, weights=weights), np.ones(3))
    np.testing.assert_allclose(np.bincount(rows, weights=weights * labels), y)


def test_unexpanded_probability_stays_at_the_parent():
    branches = [
        dict(prob=0.4, once=0.8, best=0.5, uniform=0.65, maia=0.6),
        dict(prob=0.2, once=0.4, best=0.2, uniform=0.5, maia=0.3),
    ]
    result = lines.calculate(branches)
    assert result["one"] == pytest.approx(0.72)
    assert result["two"] == pytest.approx(0.62)
    assert result["engine"] == 0.5
    assert result["best_reply"] == pytest.approx(0.56)
    with pytest.raises(ValueError, match="mass"):
        lines.calculate(branches * 2)


def test_maia3_hypothetical_replies_use_the_branch_and_opponent(monkeypatch):
    g = {"moves": ["e4", "e5", "Nf3"]}
    past = lines3.history(g, 1)
    assert len(past) == 2 and chess.Board(past[-1]).turn == chess.BLACK

    def search(_sf, fen, width, mode, legal, *, depth):
        assert len(legal) == width and mode == "classical" and depth == 7
        return [[u, "cp", 10] for u in sorted(legal)], 0.0

    class Uniform:
        def policy(self, b, _rating):
            return {m: 1 / b.legal_moves.count() for m in b.legal_moves}

    monkeypatch.setattr(lines, "search", search)
    moves = sorted(m.uci() for m in chess.Board(past[-1]).legal_moves)
    row = dict(
        site="test",
        ply=1,
        fen=past[-1],
        stm_rating=1500,
        opp_rating=1300,
        moves=[[u, 30 - j] for j, u in enumerate(moves)],
        maia=[0.35, 0.15, 0.09] + [0.01] * 17,
    )
    tree = lines.expand(row, None, Uniform())
    root, replies = lines3.tree(row, past, tree)
    assert root["history"] == past and root["stm"] == 1500
    assert [r[-1]["stm"] for r in replies] == [1300] * 3
    for u, _, _, x in replies:
        b = chess.Board(past[-1])
        b.push_uci(u)
        assert x["history"] == past + [b.fen()]

    def predict(inputs, name):
        assert name == "maia3"
        for x in inputs:
            yield np.full(len(x["moves"]), 1 / len(x["moves"]))

    monkeypatch.setattr(lines3, "neural", predict)
    branches = next(lines3.policies([(root, replies)]))
    assert sum(r["prob"] for r in branches) == pytest.approx(3 / 20)
    tree["branches"][0]["replies"].pop()
    with pytest.raises(ValueError, match="Missing"):
        lines3.tree(row, past, tree)


def test_rejects_a_mixed_lc0_cache():
    meta = {"lc0": {"binary": "digest", "identity": "engine A"}}
    saved = {"inputs": meta, "lc0": "engine A"}
    lines.validate_cache(saved, meta)
    with pytest.raises(ValueError, match="Lc0"):
        lines.validate_cache(saved | {"lc0": "engine B"}, meta)
    with pytest.raises(ValueError, match="Lc0"):
        lines.validate_cache(saved, {"lc0": {"binary": "other", "identity": "engine A"}})
