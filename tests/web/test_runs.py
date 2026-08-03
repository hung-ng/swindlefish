from __future__ import annotations

from pathlib import Path

import polars as pl

from web.api.services.runs import assign_strata, list_runs, load_run


def _run_file(tmp_path: Path) -> Path:
    rows = []
    for index in range(8):
        rows.append(
            {
                "fen": "8/8/8/8/8/8/8/K6k w - - 0 1",
                "played_uci": "a1a2",
                "stm_rating": 1500,
                "opp_rating": 1500,
                "stm_clock": float(10 * index),
                "opp_clock": 30.0,
                "base_seconds": 300.0,
                "increment": 0.0,
                "pressure": 0.2,
                "eval_cp": -500,
                "group": "escape" if index % 2 == 0 else "control",
                "time_control": "300+0",
                "ply": 40,
                "game_id": index,
            }
        )
    path = tmp_path / "swindles.parquet"
    pl.DataFrame(rows).write_parquet(path)
    return path


def test_run_loading_strata_and_listing(tmp_path: Path) -> None:
    path = _run_file(tmp_path)
    positions = assign_strata(load_run(path))
    assert len(positions) == 8
    assert positions[0].clock_advantage == -30.0
    assert {position.stratum for position in positions} == {0, 1, 2, 3}
    summaries = list_runs(tmp_path)
    assert (summaries[0].escapes, summaries[0].controls) == (4, 4)


def test_empty_inputs_are_safe(tmp_path: Path) -> None:
    assert assign_strata([]) == []
    assert list_runs(tmp_path / "missing") == []
