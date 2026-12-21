"""V6 archive, label, deployment and calibration invariants. Engines stay offline."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import chess
import numpy as np
import polars as pl
import pytest

from swindlefish.winprob.mistake import CHOICE, DETAIL, MASS, features, summary, value
from swindlefish.winprob.v5 import CLOCK, enrich
from swindlefish.winprob.v6 import BOARD, calibrate_logit, probability

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_v6 import FixedSearch, audit
from december_v6 import FREEZE, sample
from fit_mistake import OUTPUT, build, compare_models
from fit_v6 import OUT, turns
from mistake_rows import label
from rows_v6 import parse, plies, replay
from sample_v6 import choose
from v5_rows import clock_rows, flag_turn

PGN = """[Event "Rated Blitz game"]
[Site "https://lichess.org/fixture1"]
[White "Blanc"]
[Black "Noir"]
[Result "0-1"]
[WhiteElo "1810"]
[BlackElo "1795"]
[TimeControl "180+2"]
[Termination "Time forfeit"]

1. e4 { [%eval 0.2] [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] }
2. Nf3?! { [%clk 0:00:01] } 2... Nc6 { [%clk 0:02:50] } 0-1
"""


def test_sampling_ignores_analysis_and_replay_matches_reference():
    untagged = PGN.replace("[%eval 0.2] ", "")
    assert list(choose([untagged])) == [untagged]
    assert not list(choose([PGN.replace('[White "Blanc"]', '[WhiteTitle "BOT"]')]))
    assert parse(PGN.replace("[%clk 0:00:01]", "")) is None
    assert audit(PGN) == audit(untagged) == (4, 3)
    a = replay(parse(PGN), FixedSearch(), 6, 2)
    b = replay(parse(untagged), FixedSearch(), 6, 2)
    assert enrich(pl.DataFrame(a)).select(BOARD).equals(enrich(pl.DataFrame(b)).select(BOARD))
    assert [r["eval_scalar"] for r in a] == [-10, 10, -10, 10]
    assert [r["played"] for r in a] == ["e7e5", "g1f3", "b8c6", ""]
    assert [r["flagged"] for r in a] == [False, False, False, True]


def test_blocks_have_distinct_eligible_plies_and_inverse_weights():
    for n in range(2, 201):
        picks = plies("test", n)
        assert len(set(picks)) == len(picks) == min(8, n - 1)
        assert 0 < picks[0] <= picks[-1] < n
        assert picks == sorted(picks)
    counts = np.bincount([p for j in range(2000) for p in plies(str(j), 25)])[1:]
    assert np.all(abs(counts - 2000 / 3) < 100)


def test_all_turns_match_reference_across_game_boundaries_and_terminations():
    games = [
        parse(PGN),
        parse(PGN.replace("Time forfeit", "Normal")),
        parse(PGN.replace("0-1", "1-0")),
    ]
    games[1]["clock"] = games[1]["clock"][:2]
    games[1]["moves"] = games[1]["moves"][:2]
    actual = turns(pl.DataFrame([dict(g, flagged=flag_turn(g)) for g in games]))
    assert actual.columns == [*CLOCK, "flagged"]
    assert actual.rows() == [row for g in games for row in clock_rows(g)]
    assert actual["flagged"].sum() == 1


def test_future_moves_clocks_and_results_cannot_supply_features():
    first = parse(PGN)
    other = parse(PGN.replace("Nc6", "d6").replace("0:02:50", "0:00:05").replace("0-1", "1-0"))
    a, b = [replay(g, FixedSearch(), 6, 2)[2] for g in (first, other)]
    assert a["result"] != b["result"] and a["played"] != b["played"]
    assert enrich(pl.DataFrame([a])).select(BOARD).equals(enrich(pl.DataFrame([b])).select(BOARD))
    assert features(a["fen"], moves(a["fen"]), a) == features(b["fen"], moves(b["fen"]), b)


def moves(fen):
    return [(m.uci(), -20 * i) for i, m in enumerate(list(chess.Board(fen).legal_moves)[:20])]


def test_policy_does_not_train_on_outcomes_or_use_played_move_as_input():
    row = replay(parse(PGN), FixedSearch(), 6, 2)[1]
    options = moves(row["fen"])
    raw = dict(row, moves=options, maia=[1 / 20] * 20, target=[0, -500], deeper=None)
    a, b = build([raw, dict(raw, played=options[-1][0], target=[0, 100])])
    assert a["drop"][0] > 0.05 > a["drop"][1]
    assert a.select(DETAIL).row(0) == a.select(DETAIL).row(1)
    assert b.select(CHOICE).head(20).equals(b.select(CHOICE).tail(20))
    with pytest.raises(ValueError):
        features(row["fen"], options[:-1], row)
    with pytest.raises(ValueError):
        features(row["fen"], [options[1], *options[1:]], row)
    with pytest.raises(ValueError):
        features(row["fen"], [("a1a1", 0), *options[1:]], row)


def test_normalize_the_searched_moves_and_keep_the_five_point_boundary():
    q = summary([0.05, 0.051], [0.45, 0.05])
    assert q["safe_mass"] == pytest.approx(0.9)
    assert q["likely_safe"] == 1
    assert q["expected_drop"] == pytest.approx(0.0501)
    assert value(10000) == value(1000)
    with pytest.raises(ValueError):
        summary([0], [0])


class Judge:
    def __init__(self, *scores):
        self.scores = iter(scores)

    def evaluate(self, fen, depth):
        assert depth == 10
        return next(self.scores)


def test_targets_are_in_movers_perspective_and_handle_mate_and_stalemate():
    assert label(Judge(("cp", 77), ("cp", 30)), chess.STARTING_FEN, "e2e4", 10) == [77, -30]
    assert label(Judge(("cp", 17), ("mate", 2)), chess.STARTING_FEN, "e2e4", 10) == [17, -10000]
    b = chess.Board()
    for san in ("f3", "e5", "g4"):
        b.push_san(san)
    assert label(Judge(("mate", 1)), b.fen(), "d8h4", 10) == [10000, 10000]
    assert label(Judge(("cp", 1000)), "7k/8/5K2/6Q1/8/8/8/8 w - - 0 1", "g5g6", 10) == [1000, 0]


def test_positive_calibration_and_binary_metrics():
    z = np.linspace(-2, 2, 100)
    pred = probability(z, calibrate_logit(z, z < 0))
    assert (np.diff(pred) > 0).all()
    pos = pl.DataFrame(
        dict(site=[str(i) for i in range(100)], drop=z, stm_clock=z + 3, stm_rating=1600, ply=15)
    )
    table = compare_models(
        pos, dict.fromkeys(["base", "count", "board", "human", "maia", "compact"], pred), "drop"
    )
    assert table["compact"]["delta"] == 0
    assert table["compact"]["auc"] == 1
    assert len(table["compact"]["quintiles"]) == 5
    json.dumps(table, allow_nan=False)


def test_monthly_risk_sample_is_reproducible_without_taking_the_first_ply():
    rows = pl.DataFrame(
        [
            dict(site=s, ply=i, flagged=i == 8, stm_legal_moves=1 if i == 1 else 20)
            for s in ("a", "b", "c", "d")
            for i in range(1, 9)
        ]
    )
    selected = sample(rows)
    assert selected.equals(sample(rows.reverse()))
    assert selected["site"].n_unique() == len(selected) == 4
    assert selected["ply"].min() > 1 and selected["ply"].max() < 8
    assert selected["ply"].max() > 2


def test_frozen_bundles():
    lock = json.loads(FREEZE.read_text())
    for file in (OUT, OUTPUT):
        assert hashlib.sha256(file.read_bytes()).hexdigest() == lock["files"][str(file)]


def test_bundles_match_runtime_features():
    board = json.loads(OUT.read_text())
    risk = json.loads(OUTPUT.read_text())
    assert tuple(board["score"]["features"]) == tuple(board["draw"]["features"]) == BOARD
    assert tuple(board["flag"]["features"]) == CLOCK
    assert tuple(risk["risk"]["features"]) == DETAIL + MASS
    assert tuple(risk["policy"]["features"]) == CHOICE
    for site in ("lichess", "chesscom"):
        assert min(board[site]["score"][:2]) > 0
        assert board[site]["flag"][0] > 0
    assert risk["calibration"][0] > 0
