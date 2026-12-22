"""Tactical labels, time ordering and complete-game comparisons."""

import json
from pathlib import Path

import chess
import numpy as np
import opening_defense as defense
import opening_followup as followup
import opening_tactics as command
import opening_tactics_report as tactics
import opening_threats as threats
import polars as pl
import pytest
from rows_v6 import ENGINE

from swindlefish import opening_selection


def test_the_two_research_candidates_match_the_published_studies(monkeypatch):
    monkeypatch.chdir(Path(__file__).resolve().parents[2])
    selected = json.loads(command.SELECTION.read_text())["candidates"]
    prior = json.loads(Path("docs/opening-games.json").read_text())
    current = json.loads(Path("docs/opening-tactics.json").read_text())
    assert selected["early_bounded"]["sha256"] == prior["selection"]
    assert selected["equal"]["sha256"] == current["model"]
    assert selected["equal"]["uses"] == "early_bounded"
    assert current["protocol"] == command.digest(command.PLAN)
    assert not tactics.passed(current["comparisons"], current["steps"])


def test_verifier_accepts_the_training_record_and_rejects_a_changed_input(tmp_path, monkeypatch):
    assert opening_selection.ENGINE == ENGINE
    assert (command.PLAN, command.FIT, command.CHOICE) == (
        defense.PLAN,
        defense.FIT,
        defense.CHOICE,
    )
    choice = tmp_path / "candidate.json"
    choice.write_text("original")
    monkeypatch.setattr(defense, "CHOICE", choice)
    monkeypatch.setattr(command, "CHOICE", choice)
    monkeypatch.setattr(command, "FIT", tmp_path / "defense.json")
    model = {"inputs": defense.inputs()}
    command.FIT.write_text(json.dumps(model))
    assert command.load_defense() == model
    choice.write_text("changed")
    with pytest.raises(ValueError, match="defense inputs changed"):
        command.load_defense()


def test_verification_rejects_a_different_fit(tmp_path, monkeypatch):
    files = {"early_bounded": "CHOICE", "equal": "FIT"}
    selected = {}
    for name, field in files.items():
        path = tmp_path / name
        path.write_text(name)
        monkeypatch.setattr(command, field, path)
        selected[name] = dict(source=path.name, sha256=command.digest(path))
    monkeypatch.setattr(command, "SELECTION", tmp_path / "selection.json")
    command.SELECTION.write_text(json.dumps(dict(candidates=selected)))
    command.verify_selection()
    command.FIT.write_text("refitted")
    with pytest.raises(ValueError, match="equal differs"):
        command.verify_selection()


def board_after(line):
    board = chess.Board()
    for san in line.split():
        board.push_san(san)
    return board


def test_defense_labels_include_unsearched_moves_only_with_a_bound():
    board = board_after("e4 e5 Bc4 Nc6 Qh5")
    moves = list(board.legal_moves)
    assert len(moves) > 20
    scores = [(m.uci(), 0, None) for m in moves[:20]]
    profile = defense.defense_profile(board.fen(), scores)
    assert "Nf6" in profile["mate"] and "g6" not in profile["mate"]
    assert not profile["costly"]
    scores[-1] = (moves[19].uci(), -100, None)
    profile = defense.defense_profile(board.fen(), scores)
    assert set(profile["costly"]) == {board.san(m) for m in moves[19:]}
    with pytest.raises(ValueError, match="Incomplete"):
        defense.defense_profile(board.fen(), scores[:-1])


def test_queen_threat_is_present_before_the_defense_is_known():
    line = ["e4", "e5", "Bc4", "Nc6", "Qh5"]
    assert threats.first_threat(line + ["Nf6"]) == (5, True)
    assert threats.first_threat(line + ["g6"]) == (5, False)
    assert threats.first_threat(["e4", "e5", "Nc3", "Bc5", "Nf3", "Qh4", "d3"]) == (6, True)
    assert threats.first_threat(["e4", "e5", "Qh5", "Nc6"]) is None
    assert threats.first_threat(line) == (5, False)


def test_threat_replay_keeps_defender_risk_and_result_in_the_attackers_frame():
    raw = pl.DataFrame(
        dict(
            id=["a"] * 2 + ["b"] * 3,
            white=["w"] * 5,
            black=["b"] * 5,
            game=[0, 0, 1, 1, 1],
            opening=["", "e4", "", "e4", "e4 e5"],
            n=[0, 1, 0, 1, 2],
            cell=[""] * 5,
            p=[0.5, 0.47, 0.5, 0.52, 0.43],
            result=[1] * 5,
        )
    )
    test = raw[[4, 1]].select(*tactics.GAME, "n").with_columns(predicted=pl.Series([0.06, 0.02]))
    model = dict(overall={"": 0.0}, shared={"e4": 0.0})
    f = threats.forecasts(raw, test, ["e4"], model).sort("id")
    assert f["actual"].to_list() == [1, 0]
    assert f["predicted"].to_list() == [0.02, 0.06]
    assert f["previous"].to_list() == [0.5, 0.52]
    assert f["old"].to_list() == pytest.approx([0.47, 0.43])


def test_bonus_respects_the_point_cap_and_the_direction_of_the_update():
    f = pl.DataFrame(
        dict(
            p=[0.40, 0.44, 0.55],
            old=[0.40, 0.44, 0.55],
            previous=[0.5] * 3,
            adjusted=[0.5] * 3,
            predicted=[0.10, 0.02, 0.10],
        )
    )
    out = threats.bonuses(f, 0.05)
    assert out["bonus"].to_list() == pytest.approx([0.42, 0.4512, 0.55])
    assert out["centered"].to_list() == pytest.approx([0.42, 0.44, 0.55])


def test_reply_label_and_defender_alternate_without_using_a_future_move():
    f = pl.DataFrame(
        dict(
            id=["a"],
            white=["w"],
            black=["b"],
            window=[1],
            wr=[1900],
            br=[1300],
            line=["e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#"],
        )
    )
    out = defense.replies(f, "line")
    assert out["band"].to_list() == [0, 2, 0, 2, 0, 2]
    assert out["opening"][4] == "e4 e5 Bc4 Nc6 Qh5"
    assert out["reply"][4] == "Nf6"
    assert out["reply"][5] == "Qxf7#"


def test_calibration_does_not_see_outcomes_or_final_length():
    cols = dict(
        n=[1, 2],
        wr=[1550, 1550],
        br=[1500, 1500],
        spent=[0, 0],
        common=[0.0, 0.1],
        gap=[0, 0],
        safe=[0, 1],
        replies=[20, 22],
        attackers=[1, 2],
        live=[2, 4],
        y=[1, 0],
    )
    for kind in defense.RISKS:
        for field in ("possible", "risk", "prior"):
            cols[kind + "_" + field] = [0, 1]
    rows = pl.DataFrame(cols)
    changed = rows.with_columns(live=pl.lit(80), y=1 - pl.col("y"))
    for a, b in zip(defense.design(rows), defense.design(changed), strict=True):
        for k in a:
            np.testing.assert_array_equal(a[k], b[k])


def test_opening_summary_keeps_white_as_the_same_player_across_turns():
    cols = {k: [0.54, 0.45] for k in ("p", tactics.BASE, *defense.FITS)}
    rows = pl.DataFrame(dict(n=[1, 2], y=[1, 0], **cols))
    means = tactics.white_means(rows)
    assert means["y"] == 1
    assert means["p"] == pytest.approx(0.545)


def test_follow_exits_keeps_a_longer_lived_variant(tmp_path, monkeypatch):
    book = tmp_path / "book.json"
    book.write_text("{}")
    monkeypatch.setattr(followup, "BOOK", book)

    def continuation(book, batch, workers):
        n = len(batch["line"][0].split())
        return batch.select(
            *tactics.GAME, n=pl.lit(n, dtype=pl.Int32), p=pl.lit(0.5 if n < 4 else 0.55)
        )

    monkeypatch.setattr(followup, "continuations", continuation)
    ids = dict(id=["abc00"], white=["w"], black=["b"])
    active = pl.DataFrame(dict(**ids, game=[0], n=[1], p=[0.5], base=[0.5], variant=[0.49]))
    sample = pl.DataFrame(dict(**ids, result=[1], live=[6], moves=[["x"] * 6], clocks=[[180] * 6]))
    out = followup.follow_exits(sample, active, "base", track=("variant",))
    assert out["n"].to_list() == [2, 3, 4]
    assert out["different"].to_list() == [True, True, False]
    assert out["gradual"].to_list() == out["p"].to_list()
    assert out["variant"].to_list() == pytest.approx([0.51, 0.49, 0.55])


def test_mate_reset_is_immediate_and_persists_without_affecting_other_games():
    cols = dict(
        id=["a", "a", "a", "b"],
        white=["w"] * 4,
        black=["b"] * 4,
        n=[2, 3, 4, 2],
        mate=[False, True, False, False],
        previous=[0.5, 0.5, 0.97, 0.5],
        p=[0.5, 0.97, 0.03, 0.5],
        adjusted=[0.49, 0.51, 0.96, 0.49],
        gradual=[0.51, 0.96, 0.04, 0.51],
    )
    for k in defense.FITS:
        cols[k] = cols["gradual"]
        cols["previous_" + k] = cols["adjusted"]
    out = tactics.transitions(pl.DataFrame(cols).reverse())
    for key in ("reset", "combined"):
        assert out[key].to_list() == [0.51, 0.97, 0.03, 0.51]
        assert out[key + "_step"].to_list() == pytest.approx([0, 0.48, 0, 0])


def test_strata_are_disjoint_in_the_weights_and_direct_sample():
    f = pl.DataFrame(
        dict(
            id=["abc07", "abc08", "abc01", "abcff", "abc22"],
            live=[100, 100, 15, 16, 42],
            mate_exit=[False, False, False, False, True],
        )
    )
    assert f.filter(tactics.SELECTED)["id"].to_list() == ["abc07", "abc01", "abc22"]
    assert f.filter(tactics.HASH_SAMPLE)["id"].to_list() == ["abc07", "abc01"]
    assert tactics.weights(f).tolist() == [32, 32, 1, 32, 1]


def test_release_condition_rejects_amplified_steps_or_short_game_regressions():
    metric = dict(amplified=0, reversed=0, new=0)
    steps = {k: dict(scores=dict(combined=metric.copy())) for k in ("opening", "return")}
    results = dict(combined=dict(total=[-2, -3, -1], direct=[-1], short=[0]))
    assert tactics.passed(results, steps)
    steps["return"]["scores"]["combined"]["amplified"] = 1
    assert not tactics.passed(results, steps)
    steps["return"]["scores"]["combined"]["amplified"] = 0
    results["combined"]["short"] = [0.1]
    assert not tactics.passed(results, steps)
