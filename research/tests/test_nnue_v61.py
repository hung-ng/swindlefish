"""Pairing and score conversion for the browser experiment, without engine binaries."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import polars as pl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from browser_nnue_v61 import jobs, pair, select
from score_nnue_v61 import override


def frame():
    return pl.DataFrame(
        [
            dict(
                site=site,
                ply_index=i,
                flagged=i == 6,
                stm_legal_moves=1 if i == 1 else 24,
                result=0.5,
                fen=f"{site}_{i}",
                ev_cp=10,
            )
            for site in ("a", "b", "c", "d")
            for i in range(1, 7)
        ]
    )


def test_more_classical_games_and_reordered_rows_still_pair():
    classical = frame()
    nnue = classical.filter(pl.col("site") != "b").reverse().with_columns(pl.lit(25).alias("ev_cp"))
    c, n = pair(classical, nnue)
    assert c["fen"].equals(n["fen"])
    assert c["ev_cp"].max() == 10 and n["ev_cp"].min() == 25
    for altered in [
        classical.slice(1),
        classical.with_columns(pl.lit(1.0).alias("result")),
        classical.with_columns(pl.lit("bad").alias("fen")),
        classical.with_columns(pl.lit(True).alias("flagged")),
    ]:
        with pytest.raises(ValueError):
            pair(altered, nnue)


def test_sampling_never_prefers_a_particular_label_or_raw_input_order():
    f = frame()
    cfg = SimpleNamespace(count=4, multi=2)
    picked = select(f, 4)
    assert picked["site"].n_unique() == 4
    assert not picked["flagged"].any()
    assert picked["stm_legal_moves"].min() > 1
    rows = jobs(cfg, f)
    assert rows == jobs(cfg, f.reverse().with_columns(pl.lit(1.0).alias("result")))
    assert [r["lines"] for r in rows] == [1, 1, 1, 1, 20, 20]
    assert [r["fen"] for r in rows[:2]] == [r["fen"] for r in rows[4:]]
    with pytest.raises(ValueError):
        select(f, 5)


def test_app_uses_highest_score_and_keeps_distance_to_mate():
    rows = [
        {"nnue": {"moves": [["a", "cp", 0], ["b", "cp", 47]]}},
        {"nnue": {"moves": [["a", "mate", 4]]}},
        {"nnue": {"moves": [["a", "mate", -2]]}},
        {"nnue": {"moves": [["a", "cp", -1234]]}},
    ]
    scored = override(frame().head(4), rows, "nnue")
    assert scored["ev_cp"].to_list() == [47, 1000, -1000, -1000]
    assert scored["mate_sign"].to_list() == [0, 1, -1, 0]
    assert scored["is_mate"].to_list() == [0, 1, 1, 0]
    np.testing.assert_allclose(scored["mate_moves"], [np.nan, 4, 2, np.nan], equal_nan=True)
    assert scored["result"].to_list() == [0.5] * 4
