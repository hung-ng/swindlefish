"""Check leakage, sample pairing and move metrics without model files."""

import json
import sys
from pathlib import Path

import chess
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_policy_clock as clock
import next_policy_verify as verification
from next_policy import FLOOR, by_game, candidate_arrays, hits, independent_games, interval, scores
from next_policy_data import decision, identity, replay

GAME = dict(
    white_elo=1250,
    black_elo=1740,
    base_seconds=90,
    increment=1,
    starts=(90, 45),
    moves=["e4", "e5", "Nf3", "Nc6", "Bb5", "a6", "Ba4", "Nf6", "O-O", "Be7", "Re1"],
    clock=[90, 45, 80, 43, 79, 42, 73, 40, 61, 37, 55],
)


def test_history_and_clocks_stop_before_the_target():
    rows = list(replay(GAME, {1: [], 2: [], 10: []}))
    black, white, last = [r["x"] for r in rows]
    assert (black["clock"], black["other"], black["stm"], black["opp"]) == (45, 90, 1740, 1250)
    assert (white["clock"], white["other"], white["stm"], white["opp"]) == (90, 45, 1250, 1740)
    assert (last["clock"], last["other"]) == (61, 37)
    assert rows[-1]["played"] == "f1e1"
    assert [chess.Board(f).ply() for f in last["history"]] == list(range(3, 11))
    edit = GAME | dict(moves=["e4", "c5"], clock=[90, 3])
    alternate = next(replay(edit, {1: []}))
    assert alternate["x"] == black
    assert alternate["played"] != rows[0]["played"]


def test_reject_duplicate_and_invalid_candidates():
    board = chess.Board()
    board.push_san("e4")
    moves = [[m.uci(), 0] for m in board.legal_moves]
    for invalid in (moves[:-1], moves + moves, moves[:-1] + [["a8a1", 0]]):
        with pytest.raises(ValueError, match="Stockfish"):
            decision(GAME, 1, board, [board.fen()], invalid)


def test_game_id_normalizes_lichess_links():
    assert identity("https://lichess.org/game/k04Ax9Je") == identity("https://lichess.org/k04Ax9Je")
    assert identity("https://lichess.org/k04Ax9Je") != identity("https://lichess.org/k04ax9Je")


def test_capture_promotion_and_castling_candidates_are_in_legal_order():
    for fen, uci in [
        ("7k/8/2Pp4/8/8/8/8/7K w - - 0 1", "c6c7"),
        ("7k/8/8/8/8/8/1p6/6K1 b - - 0 1", "b2b1n"),
        ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8c8"),
        ("7k/8/8/2Pp4/8/8/8/7K w - d6 0 1", "c5d6"),
    ]:
        board = chess.Board(fen)
        game = GAME | dict(moves=["e4", board.san(board.parse_uci(uci))])
        row = decision(game, 1, board, [fen], [])
        x = row["x"]
        assert x["moves"] == sorted(m.uci() for m in board.legal_moves)
        assert row["played"] == uci
        _, a = clock.features(x, np.ones(len(x["moves"])) / len(x["moves"]))
        move = a[x["moves"].index(uci)]
        assert move[2] == (uci == "c5d6")
        assert move[-1] == (uci == "e8c8")


def test_clock_masks_have_no_other_time_inputs():
    x = next(replay(GAME, {1: []}))["x"]
    p = np.full(len(x["moves"]), 1 / len(x["moves"]))
    ctx, moves = clock.features(x, p)
    for name, changes in [
        ("blind", dict(base=5, inc=0, clock=0, other=0)),
        ("control", dict(clock=0, other=0)),
        ("own", dict(other=0)),
    ]:
        other, updated = clock.features(x | changes, p)
        n = clock.CONTEXT[name]
        assert other[:n] == ctx[:n]
        assert other[n:] != ctx[n:]
        assert updated == moves


def test_missing_human_move_is_a_miss_even_in_a_three_way_tie():
    p = np.array([[0.3, 0.3, 0.4, 0]])
    y = np.array([2])
    legal = np.array([[True, True, True, False]])
    mask = np.array([[True, True, False, False]])
    report = scores(p, y, legal, mask)
    assert report["first"][0] and report["top3"][0]
    assert not report["restricted_first"][0] and not report["restricted_top3"][0]
    assert hits(p, np.array([0]), mask)[0][0]
    assert report["nll"][0] == pytest.approx(-np.log(0.4))
    assert report["brier"][0] == pytest.approx(0.54)


def test_unequal_move_counts_and_missing_target_mass():
    rows = [
        dict(x=dict(moves=["a", "b"]), sf=["b", "a"], played="b"),
        dict(x=dict(moves=["a", "b", "c"]), sf=["a", "b", "c"], played="b"),
    ]
    y, legal, ranks = candidate_arrays(rows)
    assert ranks.tolist() == [[2, 1, 0], [1, 2, 3]]
    p = np.array([[1, 0, 0], [0, 0.1, 0.9]])
    values = scores(p, y, legal, ranks > 0)
    assert values["nll"][0] == pytest.approx(-np.log(FLOOR))
    assert values["top3"].all()
    p[0] = [0.9, 0, 0.1]
    with pytest.raises(ValueError, match="Invalid legal"):
        scores(p, y, legal, ranks > 0)


def test_games_contribute_once_to_the_paired_interval():
    means = by_game(np.array([0, 0, 0, 1]), np.array([-1, -1, -1, 1]))
    assert means.tolist() == [-1, 1]
    assert interval(means) == [0, -1.96, 1.96]


def test_player_sensitivity_drops_either_color_and_is_order_independent():
    sample = {"e": {4, 3}, "a": {1, 2}, "b": {2, 3}, "d": {4, 5}, "c": {8, 9}}
    selected, counts = independent_games({1, 9}, sample)
    assert selected == {"b", "d"}
    assert selected == independent_games({1, 9}, dict(reversed(sample.items())))[0]
    assert counts == dict(
        players=7, seen_earlier=2, games_with_previous_player=2, independent_games=2
    )


def test_cached_policy_rejects_mismatched_digest_and_missing_mass(tmp_path, monkeypatch):
    monkeypatch.setattr(clock, "OUT", tmp_path)
    rows = [dict(x=dict(moves=["a", "b"]))]
    path = tmp_path / "october-blitz.npz"
    np.savez(path, source="A", name="blitz", p=np.array([0.1, 0.4]))
    with pytest.raises(ValueError, match="Wrong sample"):
        clock.matrix("blitz", rows, "october", "B")
    with pytest.raises(ValueError, match="Invalid probability"):
        clock.matrix("blitz", rows, "october", "A")


@pytest.mark.parametrize("changed", ["rapid_model.pt", "checks.json", "october-rapid.npz"])
def test_verifier_rejects_stale_outputs_and_model_changes(tmp_path, monkeypatch, changed):
    manifest = tmp_path / "freeze.json"
    files = {"rapid_model.pt": "A", "checks.json": "B", "october-rapid.npz": "C"}
    manifest.write_text(json.dumps(dict(inputs=files, report="summary")))
    monkeypatch.setattr(verification, "MANIFEST", manifest)
    monkeypatch.setattr(verification, "snapshot", lambda: files)
    assert verification.verify_inputs() == "summary"
    with pytest.raises(ValueError, match="Aggregate"):
        verification.verify_report("summary", b"changed")
    files[changed] = "different"
    with pytest.raises(ValueError, match="Study input changed"):
        verification.verify_inputs()
