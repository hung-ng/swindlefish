"""Position rows with history features, built from whole-game records (curve v4).

Every feature at ply `i` reads only what the app knows when it shows that position:
the game so far (moves `0..i-1`, their evals and clocks), the position itself
(material, legal moves, check), and the headers. Nothing from move `i` onward.

Everything is from the side-to-move point of view. Array alignment follows
`swindlefish.data.games`: `eval_cp[j]` and `clock[j]` describe the position after
move `j`; `material[i]`, `legal_moves[i]` and `in_check[i]` the position before
move `i`.

The current eval enters as `ev_cp`, clamped to +/-1000 like the v2 curve, with mates
at +/-1000 and their own `mate_sign` and `mate_moves` columns. `v34_logit` is the
guarded v3.4 logit. A model that is non-decreasing in both `ev_cp` and `v34_logit`
stays non-decreasing in the eval, because `v34_logit` itself never falls as the eval
rises.
"""

from __future__ import annotations

import hashlib
import math

import numpy as np

from swindlefish.data.games import MATERIAL_WIDTH
from swindlefish.data.schema import MATE_CP

EVAL_CLAMP_CP = 1000
EVAL_HISTORY_LAGS = (1, 2, 4, 8)
EVAL_WINDOW = 10
PACE_RECENT_MOVES = 3
CLOCK_TREND_MOVES = 5

FEATURE_NAMES = (
    "ev_cp",
    "mate_sign",
    "mate_moves",
    "stm_rating",
    "opp_rating",
    "stm_clock",
    "opp_clock",
    "base_seconds",
    "increment",
    "ply",
    "stm_last_spent",
    "stm_recent_spent",
    "stm_mean_spent",
    "opp_last_spent",
    "opp_recent_spent",
    "stm_clock_drain",
    *(f"ev_lag{lag}" for lag in EVAL_HISTORY_LAGS),
    "ev_max10",
    "ev_min10",
    "stm_pawns",
    "stm_knights",
    "stm_bishops",
    "stm_rooks",
    "stm_queens",
    "opp_pawns",
    "opp_knights",
    "opp_bishops",
    "opp_rooks",
    "opp_queens",
    "stm_legal_moves",
    "opp_legal_moves",
    "in_check",
    "stm_titled",
    "opp_titled",
    "ev_std10",
    "ev_max_drop10",
    "plies_since_capture",
    "stm_fast_moves5",
    "opp_fast_moves5",
    "clock_share",
)

FAST_MOVE_SECONDS = 1.0
FAST_MOVE_WINDOW = 5


def eligible_plies(eval_cp: list, mate_in: list) -> list[int]:
    """Plies whose pre-move position has an eval: `i >= 1` with an eval after move `i-1`.

    The same rows `extract_positions` emits when every move carries a clock.
    """
    return [
        i
        for i in range(1, len(eval_cp))
        if eval_cp[i - 1] is not None or mate_in[i - 1] is not None
    ]


def sample_plies(plies: list[int], *, site: str, n: int, seed: int) -> list[int]:
    """The `n` plies with the lowest `sha256(site:ply:seed)`, as `extract_dataset` picks."""
    if len(plies) <= n:
        return plies

    def key(ply: int) -> bytes:
        return hashlib.sha256(f"{site}:{ply}:{seed}".encode()).digest()

    return sorted(sorted(plies, key=key)[:n])


def _white_eval(eval_cp: list, mate_in: list, j: int) -> float:
    """White-POV clamped eval after move `j`, mates at the clamp; NaN when absent."""
    if j < 0:
        return 0.0
    if eval_cp[j] is not None:
        return float(max(-EVAL_CLAMP_CP, min(EVAL_CLAMP_CP, eval_cp[j])))
    if mate_in[j] is not None:
        return float(EVAL_CLAMP_CP if mate_in[j] > 0 else -EVAL_CLAMP_CP)
    return math.nan


def _material_total(material: list, ply: int) -> int:
    return sum(material[ply * MATERIAL_WIDTH : (ply + 1) * MATERIAL_WIDTH])


def _spent(clock: list, base: float, increment: float, j: int) -> float:
    """Seconds the mover spent on move `j`: previous own reading minus this one plus increment."""
    before = clock[j - 2] if j >= 2 else base
    return max(0.0, before - clock[j] + increment)


def game_rows(game: dict, plies: list[int]) -> dict[str, list]:
    """Feature columns plus `result`, `eval_scalar` and `is_mate` for the given plies."""
    eval_cp = game["eval_cp"]
    mate_in = game["mate_in"]
    clock = game["clock"]
    material = game["material"]
    legal = game["legal_moves"]
    in_check = game["in_check"]
    base = float(game["base_seconds"])
    starts = game.get("starts", (base, base))
    increment = float(game["increment"])
    white_titled = 1.0 if game["white_title"] else 0.0
    black_titled = 1.0 if game["black_title"] else 0.0

    out: dict[str, list] = {name: [] for name in FEATURE_NAMES}
    out["result"] = []
    out["eval_scalar"] = []
    out["is_mate"] = []
    out["ply_index"] = []

    for i in plies:
        white = i % 2 == 0
        sign = 1.0 if white else -1.0

        # Current eval, side-to-move POV.
        if eval_cp[i - 1] is not None:
            scalar = sign * eval_cp[i - 1]
            mate_sign, mate_moves, is_mate = 0.0, math.nan, 0
        else:
            m = mate_in[i - 1] * sign
            scalar = MATE_CP if m > 0 else -MATE_CP
            mate_sign, mate_moves, is_mate = (1.0 if m > 0 else -1.0), float(abs(m)), 1
        out["ev_cp"].append(float(max(-EVAL_CLAMP_CP, min(EVAL_CLAMP_CP, scalar))))
        out["mate_sign"].append(mate_sign)
        out["mate_moves"].append(mate_moves)
        out["eval_scalar"].append(int(scalar))
        out["is_mate"].append(is_mate)

        stm_rating = game["white_elo"] if white else game["black_elo"]
        opp_rating = game["black_elo"] if white else game["white_elo"]
        out["stm_rating"].append(float(stm_rating))
        out["opp_rating"].append(float(opp_rating))
        own_start, opp_start = starts if white else starts[::-1]
        stm_clock = clock[i - 2] if i >= 2 else own_start
        opp_clock = clock[i - 1]
        out["stm_clock"].append(float(stm_clock))
        out["opp_clock"].append(float(opp_clock))
        out["base_seconds"].append(base)
        out["increment"].append(increment)
        out["ply"].append(float(i))

        # Pace. The side to move made moves i-2, i-4, ...; the opponent i-1, i-3, ...
        own = list(range(i - 2, -1, -2))
        opp = list(range(i - 1, -1, -2))
        own_spent = [_spent(clock, own_start, increment, j) for j in own[:PACE_RECENT_MOVES]]
        opp_spent = [_spent(clock, opp_start, increment, j) for j in opp[:PACE_RECENT_MOVES]]
        out["stm_last_spent"].append(own_spent[0] if own_spent else math.nan)
        out["stm_recent_spent"].append(float(np.mean(own_spent)) if own_spent else math.nan)
        moves_made = len(own)
        out["stm_mean_spent"].append(
            max(0.0, own_start + increment * moves_made - stm_clock) / moves_made
            if moves_made
            else math.nan
        )
        out["opp_last_spent"].append(opp_spent[0])
        out["opp_recent_spent"].append(float(np.mean(opp_spent)))
        if len(own) > CLOCK_TREND_MOVES:
            earlier = clock[own[CLOCK_TREND_MOVES]]
            out["stm_clock_drain"].append((earlier - stm_clock) / CLOCK_TREND_MOVES)
        else:
            out["stm_clock_drain"].append(math.nan)

        # Eval history in the current side-to-move POV. The position k plies back is
        # described by the eval after move i-1-k.
        for lag in EVAL_HISTORY_LAGS:
            j = i - 1 - lag
            out[f"ev_lag{lag}"].append(
                sign * _white_eval(eval_cp, mate_in, j) if j >= 0 else math.nan
            )
        window = [
            sign * _white_eval(eval_cp, mate_in, j)
            for j in range(max(0, i - 1 - EVAL_WINDOW), i - 1)
        ]
        window = [v for v in window if not math.isnan(v)]
        out["ev_max10"].append(max(window) if window else math.nan)
        out["ev_min10"].append(min(window) if window else math.nan)
        out["ev_std10"].append(float(np.std(window)) if len(window) >= 2 else math.nan)
        drops = [window[k] - window[k + 1] for k in range(len(window) - 1)]
        out["ev_max_drop10"].append(max(drops) if drops else math.nan)

        own_fast = [_spent(clock, own_start, increment, j) for j in own[:FAST_MOVE_WINDOW]]
        opp_fast = [_spent(clock, opp_start, increment, j) for j in opp[:FAST_MOVE_WINDOW]]
        out["stm_fast_moves5"].append(float(sum(v <= FAST_MOVE_SECONDS for v in own_fast)))
        out["opp_fast_moves5"].append(float(sum(v <= FAST_MOVE_SECONDS for v in opp_fast)))
        total_clock = stm_clock + opp_clock
        out["clock_share"].append(stm_clock / total_clock if total_clock > 0 else 0.5)

        # A capture on move j lowers the piece total between positions j and j+1.
        since = i
        for j in range(i - 1, -1, -1):
            if _material_total(material, j + 1) < _material_total(material, j):
                since = i - (j + 1)
                break
        out["plies_since_capture"].append(float(since))

        counts = material[i * MATERIAL_WIDTH : (i + 1) * MATERIAL_WIDTH]
        white_counts, black_counts = counts[:5], counts[5:]
        stm_counts, opp_counts = (
            (white_counts, black_counts) if white else (black_counts, white_counts)
        )
        for name, value in zip(
            ("pawns", "knights", "bishops", "rooks", "queens"), stm_counts, strict=True
        ):
            out[f"stm_{name}"].append(float(value))
        for name, value in zip(
            ("pawns", "knights", "bishops", "rooks", "queens"), opp_counts, strict=True
        ):
            out[f"opp_{name}"].append(float(value))
        out["stm_legal_moves"].append(float(legal[i]))
        out["opp_legal_moves"].append(float(legal[i - 1]))
        out["in_check"].append(1.0 if in_check[i] else 0.0)
        out["stm_titled"].append(white_titled if white else black_titled)
        out["opp_titled"].append(black_titled if white else white_titled)

        score = game["white_score"]
        out["result"].append(score if white else 1.0 - score)
        out["ply_index"].append(i)
    return out
