"""Full histories, zero tails and paired weighting for the opening study."""

import sys
from pathlib import Path

import chess
import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import opening_followup as followup
import opening_games as study
import opening_sample as archive
import opening_short as short

GAME = """[Event "Rated Blitz game"]
[Site "https://lichess.org/game0007"]
[UTCDate "2026.11.10"]
[White "First"]
[Black "Second"]
[WhiteElo "1812"]
[BlackElo "1789"]
[Result "1-0"]
[Termination "Normal"]
[TimeControl "180+0"]

1. e4 { [%clk 0:03:00] } e5 { [%clk 0:03:00] }
2. Nf3 { [%clk 0:02:52] } Nc6 { [%clk 0:02:56] }
3. Bb5 { [%clk 0:02:49] } a6 { [%clk 0:02:51] }
4. Ba4 { [%clk 0:02:48] } Nf6 { [%clk 0:02:46] } 1-0"""


def extract(pgn):
    return archive.extract(pgn, "2026-11", 6, sample="complete")


def test_replication_cannot_replace_the_original_selection(tmp_path, monkeypatch):
    choice = tmp_path / "candidate.json"
    stamp = tmp_path / "replication.sha256"
    plan = tmp_path / "protocol.md"
    monkeypatch.setattr(study, "CHOICE", choice)
    monkeypatch.setattr(study, "REPLICA_SELECTION", stamp)
    monkeypatch.setattr(study, "PROTOCOL", plan)
    monkeypatch.setattr(study, "read_choice", lambda: {"name": "early_bounded"})
    choice.write_text("original")
    plan.write_text(study.digest(choice))
    monkeypatch.setattr(study, "REPLICATION", False)
    assert study.candidate()["name"] == "early_bounded"
    choice.write_text("other build")
    stamp.write_text(study.digest(choice))
    with pytest.raises(ValueError, match="published run"):
        study.candidate()
    monkeypatch.setattr(study, "REPLICATION", True)
    assert study.candidate()["name"] == "early_bounded"
    choice.write_text("changed after selection")
    with pytest.raises(ValueError, match="replication mode"):
        study.candidate()


def test_complete_sample_hides_names_and_checks_even_the_last_move():
    row = extract(GAME)
    assert row[-2] == 7
    assert "First" not in row[-1] and "Second" not in row[-1] and "game0007" not in row[-1]
    assert extract(GAME.replace("game0007", "game0001"))[-1] is None
    assert extract(GAME.replace("0:02:46", "0:02:52")) is None
    assert extract(GAME.replace("180+0", "180+2")) is None
    source = pl.DataFrame(
        dict(pgn=[row[-1]], live=[7], line=[row[10]], result=[1], wr=[1812], br=[1789])
    )
    f = study.full_games(source)
    assert f["mating_move"][0] is None
    assert f["moves"][0].to_list()[-1] == "Ba4"
    assert f["clocks"][0].to_list() == [180, 180, 172, 176, 169, 171, 168]
    with pytest.raises(ValueError):
        study.full_games(source.with_columns(pgn=pl.lit(row[-1].replace("Nf6", "Nf1"))))


def test_short_study_checks_mate_on_board_and_excludes_the_final_move():
    head = GAME.split("\n\n")[0].replace("game0007", "game0001")
    moves = ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#"]
    body = " ".join(move + " { [%clk 0:03:00] }" for move in moves)
    row = archive.extract(head + "\n\n" + body + " 1-0", "2026-11", 6, sample="short")
    source = pl.DataFrame(
        dict(pgn=[row[-1]], live=[6], line=[row[10]], result=[1], wr=[1812], br=[1789])
    )
    game = study.full_games(source)
    assert game["moves"][0].to_list() == moves[:-1]
    assert game.filter(short.QUEEN_MATE).height == 1
    board = chess.Board()
    for san in moves[:4]:
        board.push_san(san)
    assert not short.both_attack(board.fen())
    board.push_san("Qh5")
    assert short.both_attack(board.fen())
    assert not short.mate_available(board)
    board.push_san("Nf6")
    previous = board.fen()
    assert short.mate_available(board)
    assert board.fen() == previous
    wrong = source.with_columns(result=pl.lit(-1), pgn=pl.lit(row[-1].replace("1-0", "0-1")))
    with pytest.raises(ValueError, match="Checkmate"):
        study.full_games(wrong)


def test_timing_counts_a_missed_mate_and_all_subsequent_differences(tmp_path, monkeypatch):
    book = tmp_path / "lines.json"
    book.write_text('{"lines":{}}')
    monkeypatch.setattr(short, "BOOK", book)
    ids = dict(id=["abc0"], white=["a"], black=["b"])
    games = pl.DataFrame(
        dict(
            **ids,
            moves=[["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Nc3"]],
            live=[7],
            mating_move=[None],
        ),
        schema_overrides={"mating_move": pl.String},
    )
    extra = pl.concat([games.select(*short.GAME)] * 3).with_columns(
        n=pl.Series([5, 6, 7]),
        p=pl.lit(0.5),
        gradual=pl.lit(0.51),
        different=pl.lit(True),
        y=pl.Series([1, 0, 1]),
    )
    result = short.mate_timing(games, extra.reverse())
    assert result["turns"] == 1
    assert result["at_or_after"] == pytest.approx(np.log(0.25 / (0.49 * 0.51)) / 7)
    assert result["queen_at_or_after"] == 0


def test_short_study_weights_only_sampled_returns():
    f = pl.DataFrame(
        dict(
            id=["abc0", "abc2", "abc1", "abc3", "abc0long"],
            live=[2, 15, 16, 39, 40],
            result=[-1, 0, 1, 0, 0],
            opening=[0.1] * 5,
            after=[0.2, 0.2, 0.2, 0.0, 0.0],
            opening_brier=[0.02] * 5,
            after_brier=[0.03, 0.03, 0.03, 0.0, 0.0],
        )
    )
    assert f.filter(short.SELECTED)["live"].to_list() == [2, 15, 16]
    weighted = short.changes(f.filter(short.SHORT))
    assert weighted["change"].to_list() == pytest.approx([0.15, 0.02, 1.7 / 16, 0.1 / 39])
    assert weighted["squared"][2] == pytest.approx(0.26 / 16)
    direct = short.changes(f.filter(short.SHORT), direct=True)
    assert direct["total"].to_list() == pytest.approx([0.3, 0.3])


def test_matching_uses_current_clocks_and_excludes_future_clocks_and_results():
    rows = pl.DataFrame(
        dict(
            n=[3] * 5,
            opening=["e4 e5 Nf3"] * 5,
            live=[10, 40, 50, 60, 70],
            reviewed_white=[True] * 5,
            wr=[1812] * 5,
            br=[1789] * 5,
            c3=[175, 175, 175, 175, 170],
            c4=[168, 180, 179, 178, 168],
            c5=[171] * 5,
            c6=[160] * 5,
            actual=[1.0, 1.0, 0.5, 0.0, 1.0],
            base=[0.55] * 5,
            corrected=[0.52] * 5,
            delta=[np.log(0.55 / 0.52)] * 5,
        )
    )
    result = short.matched(rows, 50)
    assert result["matched"] == 1
    assert result["outcome"] == 0.5
    assert result["delta"] > 0 > result["substituted"]
    changed = rows.with_columns(actual=pl.lit(0.0), live=pl.lit(100), c4=pl.lit(0))
    assert list(short.risk_features(rows)) == list(short.risk_features(changed))


def test_complete_tracking_continues_past_24_until_the_game_ends(tmp_path, monkeypatch):
    stub = tmp_path / "book.json"
    stub.write_text("{}")
    monkeypatch.setattr(followup, "BOOK", stub)

    def constant(book, batch, workers):
        return batch.select(
            *study.GAME, n=pl.col("line").str.split(" ").list.len().cast(pl.Int32), p=pl.lit(0.5)
        )

    monkeypatch.setattr(followup, "continuations", constant)
    ids = dict(id=["1"], white=["a"], black=["b"])
    active = pl.DataFrame(dict(**ids, game=[0], n=[1], p=[0.5], adjusted=[0.51]))
    players = pl.DataFrame(
        dict(**ids, live=[31], result=[1], moves=[["a"] * 31], clocks=[[180] * 31])
    )
    rows = followup.follow_exits(players, active, "adjusted")
    assert rows["n"].to_list() == list(range(2, 32))
    assert rows["different"].all()
    assert rows["gradual"][-1] == pytest.approx(0.51)
    assert rows["y"].to_list() == [0, 1] * 15


def example():
    source = pl.DataFrame(
        dict(
            id=["a", "b", "c", "d"],
            white=["x", "x", "y", "z"],
            black=["p", "q", "p", "q"],
            live=[100, 2, 13, 30],
            line=["x"] * 4,
            pgn=["sample", "sample", "sample", None],
            window=[0, 1, 1, 2],
        )
    )
    active = (
        source[[0, 1, 3]]
        .select(*study.GAME)
        .with_columns(p=pl.lit(0.5), new=pl.lit(0.6), y=pl.lit(1))
    )
    extra = (
        source[:2]
        .select(*study.GAME)
        .with_columns(
            n=pl.lit(2),
            p=pl.lit(0.5),
            gradual=pl.Series([0.5, 0.49]),
            different=pl.Series([False, True]),
            y=pl.lit(1),
        )
    )
    return source, active, extra


def test_correction_reaches_baseline_or_the_game_ends():
    source, active, extra = example()
    f = study.account(source, active, extra, "new")
    assert f["duration"].to_list() == [0, 1, 0, 0]
    assert f["outstanding"].to_list() == [False, True, False, False]
    for invalid in [
        extra[1:],
        extra.with_columns(n=pl.lit(3)),
        extra.with_columns(different=pl.lit(True)),
        pl.concat([extra, extra[:1]]),
    ]:
        with pytest.raises(ValueError, match="noncontiguous"):
            study.account(source, active, invalid, "new")


def test_supported_openings_cannot_disappear_as_unmatched_games():
    source, active, _ = example()
    source = source.with_columns(line=pl.Series(["e4 e5", "d4", "a4", "e4"]))
    lines = {"e4", "d4"}
    study.check_prefixes(source, active, lines)
    with pytest.raises(ValueError, match="opening forecast"):
        study.check_prefixes(source, active[1:], lines)
    with pytest.raises(ValueError, match="opening forecast"):
        study.check_prefixes(source, active, lines | {"e4 e5"})


def test_measures_include_zero_tails_and_games_with_no_opening_match():
    source, active, extra = example()
    f = study.account(source, active, extra, "new")
    combined = study.measure(f, 8)
    full = f.filter("complete")
    direct = study.measure(full, 1)
    assert study.score_distance(full, active, extra, "new") == pytest.approx(
        dict(changed=3, at_least_one=3, mean_abs=21 / 115, max_abs=10)
    )
    a, b = np.log(0.5 / 0.6), np.log(0.5 / 0.49)
    assert combined["total"][0] == pytest.approx((3 * a + 8 * b) / 4)
    assert direct["total"][0] == pytest.approx((2 * a + b) / 3)
    assert direct["turns"] == 115
    assert direct["per_position"][0] == pytest.approx((2 * a + b) / 115)
    assert direct["equal_game"][0] == pytest.approx((a / 100 + (a + b) / 2) / 3)
    assert direct["brier_per_position"][0] == pytest.approx(
        (2 * (0.4**2 - 0.25) + 0.51**2 - 0.25) / 115
    )
    assert combined["after"][0] == pytest.approx(8 * b / 4)
