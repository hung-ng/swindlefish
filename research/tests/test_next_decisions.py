import sys
from pathlib import Path

import chess
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_judge as judge
import next_mistakes as mistakes
import next_traps as traps
import next_warning as warning


def test_lure_and_comparison_are_selected_before_observing_play():
    rows = [
        ("a", 100, None),
        ("b", 50, None),
        ("c", -180, None),
        ("d", -185, None),
        ("e", -500, None),
    ]
    assert traps.select(rows, ["b", "c", "a"])[:3] == ("c", "d", 2)
    with pytest.raises(ValueError, match="ranking"):
        traps.select(rows, ["b", "c", "b"])
    assert traps.select([("a", 20, None), ("b", 10, None)], ["a", "b"]) is None


def test_reply_cost_is_measured_from_replying_side(monkeypatch):
    values = iter([0.7, 0.6, 0.45])
    monkeypatch.setattr(traps, "points", lambda b, sf: next(values))
    loss, cost = traps.verify_line(None, chess.STARTING_FEN, "e2e4", "e7e5")
    assert loss == pytest.approx(0.3)
    assert cost == pytest.approx(0.05)


def test_unlisted_moves_are_not_counted_as_listed_mistakes():
    row = {
        "x": {"moves": ["d2d4", "e2e4"], "ply": 0, "history": [chess.STARTING_FEN]},
        "played": "d2d4",
        "sf": ["e2e4"],
    }
    costs, drop = mistakes.labels(row, [[["e2e4", 50, None]], [["d7d5", 200, None]]])
    assert costs == [-1.0, 0.0] and drop > 0.05
    bad = np.array([costs, costs]) >= 0.05
    p = {k: np.tile([0.1, 0.9], (2, 1)) for k in mistakes.NAMES}
    results = mistakes.study(
        np.array(["g", "h"]), p, np.zeros(2, int), bad, np.ones(2, bool), np.ones(2, bool)
    )
    assert results["observed"] == results["maia"]["found"] == 0


def test_judge_picks_ignore_the_played_move_and_keep_four_per_game():
    rows = [{"game": "a", "x": {"ply": i}, "played": "e4"} for i in range(10)]
    rows.append({"game": "b", "x": {"ply": 2}, "played": "d4"})
    picks = judge.pick(rows)
    assert len(picks) == 5 and 10 in picks
    assert picks == judge.pick([r | {"played": "e5"} for r in rows])


def test_warning_distinguishes_unlisted_probability_from_listed_errors():
    design = warning.designs(
        np.array([0.3]), np.array([[-1, 0.05, 0.2]]), {"maia": np.array([[0.25, 0.59, 0.16]])}
    )
    assert design["maia_omitted"][0, -1] == pytest.approx(0.5)
    np.testing.assert_allclose(design["maia"][0, -2:], [0.5, 0.4])
