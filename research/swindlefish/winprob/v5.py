"""Shared v5 features, scoring rules and validation inputs."""

from __future__ import annotations

import chess
import numpy as np
import polars as pl
from scipy.special import expit

from swindlefish.winprob.history import FEATURE_NAMES
from swindlefish.winprob.trees import predict_logit

PIECE_VALUES = (0, 1, 3, 3, 5, 9, 0)
SIDE_FEATURES = ("loose", "cheap", "attacked", "biggest", "ring", "shelter", "passrank")
GEOMETRY = tuple(f"{side}_{key}" for side in ("us", "them") for key in SIDE_FEATURES)
# Learn the effect of the signed gap separately on games sampled without the analysis filter.
FEATURES = tuple(
    k for k in FEATURE_NAMES if k not in ("stm_titled", "opp_titled", "stm_rating", "opp_rating")
) + ("level", *GEOMETRY)
CLOCK = ("stm_clock", "opp_clock", "base_seconds", "increment", "ply", "level")
MONOTONE = {"ev_cp": 1, "stm_clock": 1, "opp_clock": -1, "clock_share": 1}


def side_features(b: chess.Board, c: chess.Color) -> list[int]:
    loose = cheap = attacked = biggest = 0
    for s in chess.scan_reversed(b.occupied_co[c] & ~b.kings):
        a = b.attackers_mask(not c, s)
        if not a:
            continue
        v = PIECE_VALUES[b.piece_type_at(s)]
        attacked += 1
        if not b.attackers_mask(c, s):
            loose += v
            biggest = max(biggest, v)
        if v > 1 and (
            (a & b.pawns) or (v > 3 and a & (b.knights | b.bishops)) or (v > 5 and a & b.rooks)
        ):
            cheap += v
    ring = chess.BB_KING_ATTACKS[b.king(c)]
    pressure = sum(bool(b.attackers_mask(not c, s)) for s in chess.scan_reversed(ring))
    pawns = b.pawns & b.occupied_co[c]
    rank = (pawns.bit_length() - 1) // 8 if c else 7 - ((pawns & -pawns).bit_length() - 1) // 8
    return [
        loose,
        cheap,
        attacked,
        biggest,
        pressure,
        (ring & pawns).bit_count(),
        rank if pawns else 0,
    ]


def geometry(board):
    return side_features(board, board.turn) + side_features(board, not board.turn)


def enrich(frame):
    return frame.with_columns(
        ((pl.col("stm_rating") + pl.col("opp_rating")) / 2).alias("level"),
        (pl.col("stm_rating") - pl.col("opp_rating")).alias("gap"),
    )


def matrix(frame, names):
    return frame.select(names).to_numpy().astype(np.float32).astype(np.float64)


def evaluate(model, frame):
    return predict_logit(model, matrix(frame, model["features"]))


def base_logits(model, frame):
    z = evaluate(model, frame)
    mask = frame["is_mate"].to_numpy().astype(bool)
    if mask.any():
        level = frame.filter(pl.Series(mask)).with_columns(
            pl.lit(0).alias("mate_sign"), pl.lit(float("nan")).alias("mate_moves")
        )
        bound = evaluate(model, level)
        z[mask] = np.where(
            frame["ev_cp"].to_numpy()[mask] > 0,
            np.maximum(z[mask], bound),
            np.minimum(z[mask], bound),
        )
    return z


def design(frame, z):
    # The bounded phase term lets us enforce positive evaluation slopes at both ends.
    phase = np.minimum(frame["ply"].to_numpy().astype(float) / 100, 1)
    gap = frame["gap"].to_numpy().astype(float) / 400
    return np.column_stack(
        [
            z * (1 - phase),
            z * phase,
            gap * (1 - phase),
            gap * phase,
            gap * (frame["base_seconds"].to_numpy() <= 120),
            1 - 2 * (frame["ply"].to_numpy().astype(float) % 2),
        ]
    )


def forecasts(bundle, frame, site="lichess"):
    z = base_logits(bundle["score"], frame)
    coef = bundle[site]
    p = expit(design(frame, z) @ coef)
    d = np.minimum(expit(evaluate(bundle["draw"], frame)), 2 * np.minimum(p, 1 - p))
    flag = expit(evaluate(bundle["flag"], frame))
    # A flag awards a draw if the opponent cannot mate.
    can_win = frame["can_win"].to_numpy()
    can_lose = frame["can_lose"].to_numpy()
    p = np.clip(p, np.where(can_lose, 0.0, 0.5), np.where(can_win, 1.0, 0.5))
    d = np.where(~can_win, 2 * p, np.where(~can_lose, 2 * (1 - p), d))
    live = p * (1 - flag) + 0.5 * flag * (~can_lose)
    return p, d, flag, live
