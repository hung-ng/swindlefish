"""Offline checks of search accounting, sampling and paired scores."""

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_adaptive as study
import next_adaptive_nnue as nnue
import next_adaptive_score as score
import next_adaptive_warm as warm


def fake_engine(lines):
    engine = SimpleNamespace(read_until=lambda _: lines)
    engine.send = lambda s: setattr(engine, "sent", s)
    return engine


def response():
    return [
        "info string classical evaluation enabled",
        "info depth 7 seldepth 9 multipv 1 score cp 12 nodes 8200 time 2 pv e2e4",
        "info depth 8 seldepth 9 multipv 1 score cp 10 nodes 9400 time 3 pv e2e4",
        "info depth 9 seldepth 9 multipv 1 score cp 11 nodes 15000 time 4 pv e2e4",
        "info depth 10 seldepth 11 multipv 1 score cp 90 upperbound nodes 20013 time 5 pv d2d4",
        "bestmove d2d4",
    ]


BOARD = (2, "fen", {"e2e4", "d2d4"})


def test_interrupted_iteration_costs_nodes_but_does_not_supply_the_score():
    engine = fake_engine(response())
    result = study.search(engine, BOARD, nodes=20_000)
    assert engine.sent == "ucinewgame\nposition fen fen\ngo nodes 20000"
    assert result["cp"] == [12, 10, 11]
    assert result["move"] == "e2e4"
    assert result["depth"] == 9
    assert result["nodes"] == 20_013


def test_complete_depth_keeps_last_score_and_rejects_wrong_evaluator_or_move():
    lines = [*response()[:-2], "bestmove e2e4"]
    result = study.search(fake_engine(lines), BOARD, depth=9)
    assert result["cp"] == [12, 10, 11]
    for bad in [lines[1:], [*lines[:-1], "bestmove a2a3"], response()]:
        with pytest.raises(ValueError):
            study.search(fake_engine(bad), BOARD, depth=9)


def test_before_after_pairs_exclude_initial_forced_and_final_moves(monkeypatch):
    rows = [
        ("first", 20, {"a", "b"}, "a"),
        ("forced", 20, {"a"}, "a"),
        ("them", 1, {"a", "b"}, "b"),
        ("before", 20, {"a", "b"}, "b"),
        ("after", 1, {"a"}, "a"),
        ("last", 20, {"a", "b"}, "a"),
        ("terminal", 1, set(), None),
    ]
    monkeypatch.setattr(study, "boards", lambda _: rows)
    assert study.positions(dict(plies=6, site="x")) == [
        (3, "before", {"a", "b"}),
        (4, "after", {"a"}),
    ]


def probe(*cp, nodes=20_000):
    return dict(cp=list(cp), nodes=nodes, target=20_000, ms=1, depth=9, move="a")


def test_rank_uses_points_saturation_and_skips_searches_that_finished_early():
    rows = [
        probe(0, 0, 0),
        probe(-500, 0, 500, nodes=800),
        probe(10, 35, -35),
        probe(1000, 1400, 1500),
    ]
    assert study.select(rows, "1", True) == [2]
    changed = [p | dict(cp=[0, 0, 0]) for p in rows]
    assert study.select(changed, "1", False) == study.select(rows, "1", False)


def test_debit_actual_nodes_and_detect_wrong_target(monkeypatch):
    def search(engine, board, *, nodes):
        return dict(target=nodes, nodes=nodes + 8)

    monkeypatch.setattr(study, "search", search)
    out = study.allocate(None, [BOARD, BOARD], [1, 0], 160_000)
    assert out["1"]["target"] == 80_000
    assert out["0"]["target"] == 79_992
    score.audit_budget(list(out.values()), 160_000)
    out["0"]["target"] += 1
    with pytest.raises(ValueError):
        score.audit_budget(list(out.values()), 160_000)


def test_time_and_nodes_include_probes_even_when_replaced():
    extra = dict(nodes=80_002, ms=4, depth=12)
    row = dict(
        probe=[probe(1)] * 4,
        adaptive={"2": extra},
        adaptive_ms=0.2,
        reference=[dict(depth=11)] * 4,
    )
    costs = score.cost([row], "adaptive")
    assert costs["searches"] == 5
    assert costs["nodes"] == 160_002
    assert costs["seconds"] == pytest.approx(0.0082)
    assert costs["shallower_than_reference"] == 3
    assert score.outputs(row, "adaptive")[2] == extra


def test_balance_check_and_selected_board_error():
    row = dict(
        plies=[1, 2, 3, 4],
        probe=[probe(100)] + [probe(0)] * 3,
        adaptive={"0": probe(0, nodes=80_000)},
        random={"2": probe(0, nodes=80_000)},
        uniform=[probe(0, nodes=40_000)] * 4,
        reference=[probe(0)] * 4,
    )
    assert score.within_budget(row)
    row["random"]["2"]["nodes"] += 200
    assert not score.within_budget(row)
    summary = score.allocation([row])
    assert summary["selected"]["boards"] == 1
    assert summary["selected"]["probe_mae_pp"] > 0
    assert summary["selected"]["adaptive_mae_pp"] == summary["remaining"]["adaptive_mae_pp"] == 0


def test_score_drop_reverses_successor_and_keeps_games_paired():
    flat = [probe(100), probe(-100)]
    error = [probe(100), probe(100)]
    assert score.drops(flat) == [0]
    assert score.drops(error)[0] > 0.05
    first = dict(probe=error, adaptive={}, random={}, uniform=flat, depth12=flat, reference=flat)
    second = {k: v * 3 if isinstance(v, list) else v for k, v in (first | dict(probe=flat)).items()}
    report = score.compare([first, second], "reference")
    assert report["moves"] == 4
    assert report["call_counts"]["adaptive"] == dict(extra=1, missed=0)
    assert report["game_means"]["adaptive"]["call_disagreement_pct"] == 50
    assert report["paired"]["adaptive_minus_uniform"]["call_disagreement_pct"]["higher"] == 1
    assert score.paired([1, 2, 3], [2, 3, 4])["ci95"] == [-1, -1]


def test_nnue_sample_includes_each_window():
    picks = nnue.subset([dict(id=str(i)) for i in range(316 * 8, 380 * 8)])
    windows = [int(j["id"]) % 8 for j in picks]
    assert [windows.count(window) for window in range(8)] == [16] * 8


@pytest.mark.parametrize("game_id", ["0", "1"])
def test_warm_pass_retains_winner_and_cold_pass_restarts(monkeypatch, game_id):
    engines = [SimpleNamespace(read_until=None), SimpleNamespace(read_until=None)]
    boards = [(i, f"fen-{i}", set()) for i in range(4)]
    calls = []

    def search(engine, board, *, nodes):
        i, fen, _ = board
        if nodes == study.PROBE:
            engine.last = fen
            return probe(0, [10, 5, 80, 40][i], 0)
        if isinstance(engine, warm.SameBoard):
            assert engine.engine.last == fen == "fen-2"
            calls.append(("warm", i, nodes))
        else:
            calls.append(("cold", i, nodes))
        return probe(0, nodes=nodes)

    monkeypatch.setattr(warm, "search", search)
    monkeypatch.setattr(warm, "allocate", lambda *args: {})
    row = warm.trial(engines, boards, game_id)
    assert sorted(calls) == [("cold", 2, 80_000), ("warm", 2, 80_000)]
    assert row["warm"].keys() == row["cold"].keys() == {"2"}
    assert sum(r["nodes"] for r in score.bill(row, "warm")) == 4 * study.NODES


def test_warm_command_preserves_hash_only_for_same_board():
    engine = fake_engine(response())
    replay = warm.SameBoard(engine, "fen")
    study.search(replay, BOARD, nodes=20_000)
    assert engine.sent == "position fen fen\ngo nodes 20000"
    with pytest.raises(ValueError, match="changed boards"):
        study.search(replay, (8, "other", BOARD[2]), nodes=20_000)
