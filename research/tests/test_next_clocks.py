import sys
from pathlib import Path

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_clock_scope as scope
import next_fresh as fresh
import next_fresh_sample as sample
import next_score as metrics
import next_time as clock


def test_game_and_turn_weights_answer_different_questions():
    f = pl.DataFrame({"site": ["a", "a", "a", "b"], "result": [1, 1, 1, 0]})
    result = metrics.paired(f, np.full(4, 0.5), np.full(4, 0.7))
    assert result["delta"] > 0 > result["turn"]["delta"]
    with pytest.raises(ValueError, match="Repeated"):
        metrics.separate(f, f.tail(1))
    with pytest.raises(ValueError, match="forecast"):
        metrics.paired(f, np.full(4, np.nan), np.zeros(4))


def test_clock_selection_uses_time_before_move_and_keeps_an_unplayed_flag():
    g = dict(
        site="a",
        moves=["e4", "e5", "Nf3", "Nc6"],
        clock=[3, 2, 1, 0],
        base_seconds=10,
        termination="Time forfeit",
        white_score=0,
    )
    assert sample.select(g, sample.GENERAL) == ([3, 4], None)
    # Black's last clock was observed only after the final played move.
    g["clock"][-1] = 20
    assert sample.select(g, sample.GENERAL) == ([3, 4], None)
    g["termination"] = "Normal"
    assert sample.select(g, sample.GENERAL) == ([3], None)
    turns, pick = sample.select(g, 0)
    assert 1 <= pick < 4 and turns == sorted({3, pick})


def test_simpler_clock_correction_respects_increment_boundary_and_direction():
    f = pl.DataFrame(
        {
            "stm_clock": [0, 2, 10, 20, 0],
            "opp_clock": [10, 10, 10, 1, 10],
            "increment": [0, 0, 0, 0, 1],
        }
    )
    z = np.full(5, 0.3)
    q = fresh.adjust(f, z, [1, 0, 0, -0.2, 0.1])
    np.testing.assert_allclose(q, [0.1, 0.14, 0.3, 0.39, 0.3])
    with pytest.raises(ValueError, match="slopes"):
        fresh.adjust(f, z, [1, 0, 0, 0.1, 0.2])


def test_timeouts_preserve_insufficient_material_draws():
    f = pl.DataFrame({"can_lose": [True, False]})
    np.testing.assert_allclose(clock.live(f, np.array([0.5, 0.5]), np.ones(2)), [0, 0.5])


def test_clock_sensitivity_groups_do_not_include_primary_turns():
    g = dict(
        site="a", moves=["e4", "e5", "Nf3", "Nc6"], clock=[2, 4, 5, 1], base_seconds=60, increment=0
    )
    assert scope.select(g) == {1: "opponent", 3: "transition"}
    assert scope.select(g | {"increment": 1}) == {}


def test_player_interval_counts_rematches_once():
    f = pl.DataFrame({"site": ["g", "h"], "result": [1, 0]})
    p = np.full(2, 0.5)
    q = np.full(2, 0.6)
    ci = metrics.player_interval(f, p, q, {"g": ("a", "b"), "h": ("b", "a")})
    assert ci[0] == pytest.approx(ci[1])
    independent = metrics.player_interval(f, p, q, {"g": ("a", "b"), "h": ("c", "d")})
    np.testing.assert_allclose(independent, metrics.paired(f, p, q)["ci"])
