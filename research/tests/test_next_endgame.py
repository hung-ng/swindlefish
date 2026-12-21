"""Checks for move selection, tablebase orientation and held-out endgame scoring."""

import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace

import chess
import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_endgame as study
import next_endgame_fetch as download
import next_endgame_report as report
from rows_v6 import replay


def test_only_matching_archive_windows_and_cache_names():
    windows = list(study.windows())
    assert len(windows) == 152
    assert len({study.cache_path(path) for _, path in windows}) == len(windows)
    assert set(study.TRAIN).isdisjoint(study.TEST)
    assert max(study.TRAIN) < min(study.TEST)
    for month, path in windows:
        assert "2026-01" <= month <= "2026-11"
        assert path.stem.startswith(month)
        if month in study.TEST:
            assert path.parents[1].name == ("v61" if month == "2026-11" else "v6")


def test_download_rejects_changed_table_before_install(tmp_path, monkeypatch):
    path = tmp_path / "KQvK.rtbw"
    digest = hashlib.sha256(b"valid").hexdigest()
    monkeypatch.setattr(
        download.subprocess, "run", lambda args, check: args[-1].write_bytes(b"bad")
    )
    with pytest.raises(ValueError, match="Checksum"):
        download.fetch(path, path.name, "sha256", digest)
    assert not path.exists()


@pytest.mark.parametrize("color", [chess.WHITE, chess.BLACK])
def test_choices_use_mover_perspective_and_restore_board(color):
    board = chess.Board("7k/5P2/4K3/8/8/8/8/8 w - - 0 1")
    if color == chess.BLACK:
        board = board.mirror()
    root = board.fen()

    def probe(b):
        if b.turn == color:
            return 2
        return {chess.QUEEN: -2, chess.ROOK: -1, chess.BISHOP: 2}.get(b.peek().promotion, 0)

    counts, outcomes = study.choices(board, SimpleNamespace(probe_wdl=probe))
    assert board.fen() == root and not board.move_stack
    assert counts == {"wins": 2, "losses": 1, "draws": 8, "cursed": True}
    assert len(outcomes) == board.legal_moves.count()
    assert next(v for move, v in outcomes.items() if move.promotion == chess.BISHOP) == -2
    always_won = SimpleNamespace(probe_wdl=lambda b: 2 if b.turn == color else -2)
    assert study.choices(board, always_won) is None
    assert study.choices(board, SimpleNamespace(probe_wdl=lambda b: 0)) is None
    assert study.choices(chess.Board(), None) is None


def test_first_opportunity_per_cohort_never_uses_the_unplayed_last_turn(monkeypatch):
    initial = chess.Board("7k/4p3/4R3/8/8/8/3P4/K7 w - - 0 1")
    monkeypatch.setattr(chess, "Board", initial.copy)

    def probe(board):
        if board.turn == chess.WHITE:
            return 2
        return -2 if board.peek().from_square in (chess.E6, chess.E7) else 0

    wdl = SimpleNamespace(probe_wdl=probe)
    dtm = SimpleNamespace(probe_dtm=lambda board: 15)
    moves = ["Rxe7", "Kg8", "Re6"]
    selected = study.decisions(moves, wdl, dtm)
    assert list(selected) == [0, 2]
    assert selected[0]["first"] and selected[0]["dtm"] is None
    assert not selected[2]["first"] and selected[2]["dtm"] == 15
    assert selected[2]["after"] == 2
    assert list(study.decisions(moves[:2], wdl, dtm)) == [0]
    other = study.decisions([*moves[:2], "d4"], wdl, dtm)
    assert other[2] == selected[2] | {"after": 0}


def test_no_move_or_current_clock_in_forecast_inputs():
    g = dict(
        site="sample",
        white_elo=1200,
        black_elo=1700,
        white_title="",
        black_title="",
        moves=["e4", "e5", "Nf3", "Nc6"],
        clock=[155, 73, 130, 2],
        termination="Normal",
        white_score=1,
        tagged=False,
        base_seconds=180,
        increment=0,
    )
    engine = SimpleNamespace(evaluate=lambda fen, depth: ("cp", 80))
    first = replay(g, engine, 6, 10, selected=[3])[0]
    changed = g | dict(white_score=0, moves=[*g["moves"][:3], "d6"], clock=[155, 73, 130, 70])
    second = replay(changed, engine, 6, 10, selected=[3])[0]
    assert first["stm_clock"] == 73 and first["opp_clock"] == 130
    assert first["stm_rating"] == 1700 and first["result"] == 0
    assert first["result"] != second["result"]
    info = dict(wins=1, draws=2, losses=0, tactical=1, winning_tactical=1)
    f = pl.DataFrame([r | info | {"after": a} for r, a in [(first, 2), (second, 0)]])
    for matrix in report.design(f):
        np.testing.assert_array_equal(matrix[0], matrix[1])


def test_predictions_ignore_test_labels_and_paired_deltas_use_same_game():
    x = np.arange(18).reshape(9, 2)
    y = np.array([1, 0, 0.5] * 3)
    train = np.arange(len(x)) < 6
    p = report.fit(x, y, train)
    np.testing.assert_allclose(p, report.fit(x, np.where(train, y, 0), train))
    equal = report.paired(y[~train], {"a": p, "b": p}, [("a", "b")])
    assert equal["change"]["b - a"] == [0, 0, 0]
    with pytest.raises(ValueError, match="Duplicate"):
        report.study(pl.DataFrame({"site": ["a", "a"]}), {})


def test_move_preservation_and_final_results_are_distinct():
    f = pl.DataFrame(
        {
            "after": [-2, 0, 2],
            "result": [1.0, 0.5, 0.0],
            "stm_clock": [2, 3, 10],
            "stm_rating": [1199, 1200, 1600],
            "wins": [1, 1, 2],
            "winning_tactical": [0, 1, 0],
            "pieces": [5, 4, 3],
            "increment": [0, 0, 1],
            "time_forfeit": [False, False, True],
        }
    )
    g = report.groups(f, small=False)
    assert g["overall"] == dict(games=3, gave_up_win=2, to_loss=1, won=1, drawn=1, time_forfeit=1)
    assert g["only_quiet_under10"]["won"] == 1
    assert g["seconds"]["3_to_9"]["drawn"] == 1
    assert g["after"]["win"]["won"] == 0
    assert g["multiple_10plus"]["time_forfeit"] == 1


@pytest.mark.skipif(not (study.TABLES / "kqk.gtb.cp4").exists(), reason="local endgame tables")
def test_real_tables_distinguish_stalemate_and_mate():
    board = chess.Board("7k/8/5KQ1/8/8/8/8/8 w - - 0 1")
    with (
        chess.syzygy.open_tablebase(study.TABLES) as tables,
        chess.gaviota.open_tablebase(str(study.TABLES)) as distances,
    ):
        counts, outcomes = study.choices(board, tables)
        assert distances.probe_dtm(board) == 1
        assert counts["wins"] == 14 and counts["draws"] == 9
        assert outcomes[board.parse_san("Qg7#")] == 2
        assert outcomes[board.parse_san("Qf7")] == 0
        # Two checks let Black take the queen for a draw. Other checks win.
        assert report.tactical_moves(board.fen(), tables) == (6, 4)
        assert report.tactical_moves("7k/5P2/4K3/8/8/8/8/8 w - - 0 1", tables) == (4, 2)
