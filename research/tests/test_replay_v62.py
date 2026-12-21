"""Offline checks of replay eligibility, candidate alignment, pairing and weighting."""

from __future__ import annotations

import hashlib
import json
import sys
from copy import deepcopy
from pathlib import Path

import chess
import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import replay_v62 as replay
import score_replay_v62 as score
from label_replay_v62 import checked

PGN = """[Event "Rated Blitz game"]
[Site "https://lichess.org/private1"]
[White "Real first handle"]
[Black "Real second handle"]
[WhiteElo "1250"]
[BlackElo "1530"]
[TimeControl "180+0"]
[Termination "Normal"]
[Result "0-1"]

1. f3 { [%clk 0:02:49] } e5 { [%clk 0:02:51] }
2. g4 { [%clk 0:02:46] } Qh4# { [%clk 0:02:33] } 0-1"""


def test_sampling_keeps_tagged_games_and_only_counts_eligible_ones(monkeypatch):
    monkeypatch.setattr(replay, "START", 1)
    monkeypatch.setattr(replay, "WINDOWS", 2)

    def window(path):
        i = path.stem[-1]
        games = [PGN.replace("private1", f"ID{i}{j}") for j in range(4)]
        games[1] = games[1].replace("1. f3 {", "1. f3 { [%eval -0.4]")
        games.insert(1, PGN.replace("[%clk 0:02:49]", ""))
        return games

    monkeypatch.setattr(replay, "read", window)
    jobs = replay.sample(2)
    assert [j["tagged"] for j in jobs] == [True, True, False, False]
    assert jobs[2:] == replay.sample(1, offset=1)
    assert jobs[:2] == replay.sample(1)
    for job in jobs:
        exposed = replay.public(job)
        assert set(exposed) == {"id", "pgn", "plies", "white"}
        assert "handle" not in exposed["pgn"] and "ID" not in exposed["pgn"]
        assert exposed["pgn"].count("[%clk") == 4
    for count, offset in [(1, -1), (0, 0), (2, 749)]:
        with pytest.raises(ValueError):
            replay.sample(count, offset)
    monkeypatch.setattr(replay, "read", lambda _: [PGN, PGN])
    with pytest.raises(ValueError, match="repeated"):
        replay.sample(1)


def example():
    job = dict(
        id="0000",
        pgn=replay.strip_names(PGN, 0),
        plies=4,
        result=0,
        tagged=False,
        white=False,
        window=0,
    )
    b = chess.Board()
    rows = []
    searches = []
    for i, (san, stm, opp) in enumerate(
        [("f3", 180, 180), ("e5", 180, 169), ("g4", 169, 171), ("Qh4#", 171, 166)]
    ):
        own = b.turn == job["white"]
        choices = [[m.uci(), -j, None] for j, m in enumerate(b.legal_moves)]
        searches.append(choices[: 20 if own else 1])
        rows.append(
            dict(
                ply=i + 1,
                own=own,
                white=b.turn,
                cp=0,
                stm=stm,
                opp=opp,
                v2=0.4,
                v4=0.6,
                v6=0.5,
                played=0.7,
                cost=0.0,
                risk=0.2,
                flag=0.02,
                live=0.686,
            )
        )
        b.push_san(san)
    assert b.is_checkmate()
    searches.append([])
    record = dict(
        id=job["id"],
        engine="sf16-classical",
        rows=rows,
        candidates=searches,
        steps=[dict(n=0, rows=[]), dict(n=2, rows=rows[:1])],
    )
    return job, record


def test_mover_clock_label_and_mate_alignment():
    job, record = example()
    turns, decisions = score.checked_rows(job, record)
    assert [t["y"] for t in turns] == [1, 0, 1]
    assert [d["played"] for d in decisions] == ["e7e5", "d8h4"]
    assert decisions[0]["stm_rating"] == 1530
    assert (decisions[1]["stm_clock"], decisions[1]["opp_clock"]) == (171, 166)
    assert [d["ply"] for d in decisions] == [1, 3]
    assert all(t["n"] == 3 and t["middle"] is None for t in turns)
    for section, index, mutate in [
        ("candidates", 1, lambda row: row.pop()),
        ("candidates", 0, lambda row: row[0].__setitem__(0, "d1d8")),
        ("candidates", 4, lambda row: row.append(["a1a2", 0, None])),
        ("rows", 1, lambda row: row.update(stm=171)),
        ("rows", 2, lambda row: row.update(white=False)),
        ("rows", 3, lambda row: row.pop("risk")),
    ]:
        copy = deepcopy(record)
        mutate(copy[section][index])
        with pytest.raises(ValueError):
            list(checked(job, copy))


def test_cached_comparisons_hold_search_grade_and_clock_boundary_fixed():
    _, r = example()
    r["rows"][1]["stm"] = 2
    r["rows"][3]["stm"] = 3
    alternative = deepcopy(r)
    alternative["rows"][1].update(risk=0.11, flag=0.3, live=0.49)
    score.same_search(r, alternative)
    for field in ("cost", "played", "stm", "live", "flag"):
        changed = deepcopy(alternative)
        changed["rows"][3][field] += 0.001
        with pytest.raises(ValueError):
            score.same_search(r, changed)
    alternative["candidates"][1].reverse()
    with pytest.raises(ValueError, match="search"):
        score.same_search(r, alternative)


def test_intervals_count_games_and_long_games_can_reverse_the_average():
    sites = np.array(["a", "b", "b", "b"])
    d = np.array([-0.3, 0.1, 0.1, 0.1])
    stats = score.clustered(sites, d)
    assert stats["games"] == 2
    assert stats["delta"] == pytest.approx(0)
    assert stats["ci"][1] == pytest.approx(1.96 * np.sqrt(0.18) / 4)
    f = pl.DataFrame(
        dict(
            site=sites,
            n=[1, 3, 3, 3],
            y=[1.0] * 4,
            own=[True] * 4,
            tagged=[False] * 4,
            ply=[2, 2, 3, 4],
            stm=[30] * 4,
            v2=[0.5] * 4,
            v4=[0.5] * 4,
            v6=[0.5] * 4,
            played=[0.95, 0.38, 0.38, 0.38],
        )
    )
    out = score.summarize_frame(f)
    assert out["per_game"]["v6"]["delta"] < 0 < out["per_turn"]["v6"]["delta"]
    assert out["models"]["played"]["game_loss"] == pytest.approx(-np.log(0.95 * 0.38) / 2)
    score.matched(f, f.head(1))
    with pytest.raises(ValueError, match="Unmatched"):
        score.matched(f, f.head(1).with_columns(pl.lit(4).alias("ply")))


def test_resuming_requires_the_same_roster_and_bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(score, "ROOT", tmp_path)
    asset = tmp_path / "build-classical"
    asset.mkdir()
    (asset / "script").write_text("build A")
    folder = tmp_path / "classical"
    folder.mkdir()
    jobs = [{"id": "001"}]
    sample = hashlib.sha256(json.dumps(jobs).encode()).hexdigest()
    manifest = dict(sample=sample, build=replay.build_id(asset), mode="classical")
    (folder / "manifest.json").write_text(json.dumps(manifest))
    assert score.check_manifest(folder, jobs) == manifest
    with pytest.raises(ValueError, match="changed"):
        score.check_manifest(folder, [])
    (asset / "script").write_text("build B")
    with pytest.raises(ValueError, match="changed"):
        score.check_manifest(folder, jobs)


def test_legal_reference_tracks_omitted_moves_without_renormalizing():
    record = dict(legal={"a": 0.15, "b": 0.25, "c": 0.6}, moves=[["a", 20], ["b", 15]], played="c")
    other = dict(legal={"a": 0.8, "b": 0.2}, moves=record["moves"], played="b")
    result = score.legal_coverage([record, other])
    assert result["mean_searched_mass"] == pytest.approx(0.7)
    assert result["correct_outside_search"] == result["top_choice_omitted"] == 1
    assert result["stockfish_top1"] == 0
    assert result["stockfish_top3"] == 0.5
    assert result["top1"] == 0.5
    with pytest.raises(ValueError, match="reference"):
        score.legal_coverage([record | dict(played="unknown")])


def test_influence_removes_every_turn_for_a_game():
    names = np.array(["x", "x", "y", "z"])
    diff = np.array([0.1, 0.3, -0.1, -0.3])
    out = score.influence(names, diff)
    assert out["improved"] == 2
    assert out["leave_one_out"] == pytest.approx([-0.2, 0.05])
    assert score.influence(names[:2], diff[:2]) is None
