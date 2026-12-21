"""Measure analysis selection and audit confident errors on played chess decisions."""

from __future__ import annotations

import json
from pathlib import Path

import chess
import numpy as np
import polars as pl
from fit_v6 import OUT, load
from sample_v6 import CAL, ROOT, TEST, TRAIN
from validate_v5 import losses, tree4
from validate_v6 import align

from swindlefish.winprob.v5 import forecasts as v5
from swindlefish.winprob.v6 import forecasts

CACHE = Path("data/v61/failures")
WIDE = 250


def estimate(group, x):
    """Approximate 95% interval for a row average, clustering by game."""
    avg = float(np.mean(x))
    if len(np.unique(group)) < 2:
        return {"mean": avg, "ci": None}
    sums = np.bincount(group, weights=x - avg)
    span = float(1.96 * np.linalg.norm(sums) / len(x))
    return {"mean": avg, "ci": [avg - span, avg + span]}


def _quality(games, y, a, b, contribution_scale):
    diff = losses(y, b) - losses(y, a)
    return {
        "games": len(np.unique(games)),
        "rows": len(games),
        "reference": float(losses(y, a).mean()),
        "candidate": float(losses(y, b).mean()),
        "delta": estimate(games, diff),
        "contribution": float(diff.sum() / contribution_scale),
    }


def _tail(games, y, p, clocks, tags, gap, cp, flags):
    mover = p >= 0.5
    leader_score = np.where(mover, y, 1 - y)
    expected = np.maximum(p, 1 - p)
    clock = np.where(mover, clocks[0], clocks[1])
    high = expected >= 0.90
    masks = {
        "at_least_90": high,
        "at_least_95": expected >= 0.95,
        "low_clock": high & (clock <= 10),
        "more_time": high & (clock > 10),
        "tagged": high & tags,
        "untagged": high & ~tags,
    }
    out = {}
    for name, m in masks.items():
        if not m.any():
            continue
        wrong = m & (leader_score == 0)
        out[name] = {
            "games": len(np.unique(games[m])),
            "rows": int(m.sum()),
            "predicted": float(expected[m].mean()),
            "actual": float(leader_score[m].mean()),
            "overprediction": estimate(games[m], expected[m] - leader_score[m]),
            "lost_rows": int(wrong.sum()),
            "lost_games": len(np.unique(games[wrong])),
            "lost_with_rating_edge": int((wrong & (np.where(mover, gap, -gap) > WIDE)).sum()),
            "lost_with_300cp_edge": int((wrong & (np.where(mover, cp, -cp) >= 300)).sum()),
        }
        if flags is not None:
            out[name].update(
                lost_timeout_rows=int((wrong & flags).sum()),
                lost_timeout_games=len(np.unique(games[wrong & flags])),
            )
    return out


def diagnose(f: pl.DataFrame, reference, candidate):
    """Compare aligned mover scores. Tags and results only define retrospective slices.

    Pass arrays in original row order, including flag rows if these are in f.
    A game-level boolean timeout column is optional.
    """
    a, b = (np.asarray(p, dtype=float) for p in (reference, candidate))
    if a.shape != (len(f),) or b.shape != (len(f),):
        raise ValueError("Expected one forecast for each frame row")
    if "flagged" in f.columns:
        keep = ~f["flagged"].to_numpy().astype(bool)
        f, a, b = f.filter(keep), a[keep], b[keep]
    if not len(f) or not all(((p >= 0) & (p <= 1)).all() for p in (a, b)):
        raise ValueError("Need played decisions and valid scores")
    group = np.unique(f["site"].to_numpy(), return_inverse=True)[1]
    y = f["result"].to_numpy().astype(float)
    if not np.isin(y, [0.0, 0.5, 1.0]).all():
        raise ValueError("Expected a final chess score")
    tags = f["tagged"].to_numpy().astype(bool)
    gap = f["gap"].to_numpy()
    cp = f["ev_cp"].to_numpy()
    clock = (f["stm_clock"].to_numpy(), f["opp_clock"].to_numpy())
    speed = (f["base_seconds"] + 40 * f["increment"]).to_numpy()
    wide = np.abs(gap) > WIDE
    favorite = np.where(gap > 0, y, 1 - y)
    cuts = {
        "overall": np.ones(len(f), bool),
        "within_250": ~wide,
        "wide": wide,
        "wide_upset": wide & (favorite == 0),
        "wide_favorite_won": wide & (favorite == 1),
        "wide_draw": wide & (favorite == 0.5),
        "bullet": speed < 180,
        "blitz": (speed >= 180) & (speed < 480),
        "slower": speed >= 480,
        "either_low": np.minimum(*clock) <= 10,
        "wide_under_100cp": wide & (np.abs(cp) < 100),
        "under_100cp": np.abs(cp) < 100,
        "at_least_300cp": np.abs(cp) >= 300,
        "opening": f["ply"].to_numpy() <= 10,
        "late": f["ply"].to_numpy() >= 60,
        "under_1500": f["level"].to_numpy() < 1500,
    }
    flags = f["timeout"].to_numpy().astype(bool) if "timeout" in f.columns else None
    if flags is not None:
        cuts["timeout"] = flags
    out = {}
    for label, mask in (("tagged", tags), ("untagged", ~tags), ("all", cuts["overall"])):
        if not mask.any():
            continue
        table = {}
        for name, subset in cuts.items():
            m = mask & subset
            if not m.any():
                continue
            table[name] = _quality(group[m], y[m], a[m], b[m], mask.sum())
            if name in ("wide", "wide_under_100cp"):
                table[name]["favorite_score"] = {
                    "observed": float(favorite[m].mean()),
                    "reference": float(np.where(gap[m] > 0, a[m], 1 - a[m]).mean()),
                    "candidate": float(np.where(gap[m] > 0, b[m], 1 - b[m]).mean()),
                }
        out[label] = table
    out["tail"] = _tail(group, y, b, clock, tags, gap, cp, flags)
    return out


def rating_effect(gap, original, equal):
    """Effect of restoring the true gap from equal ratings at the same mean."""
    change = (original - equal) * np.sign(gap)
    size = np.abs(gap)
    return {
        key: dict(
            rows=int(mask.sum()),
            mean=float(change[mask].mean()),
            reversed=int((change[mask] < 0).sum()),
            below_minus_5pp=int((change[mask] < -0.05).sum()),
        )
        for key, mask in (
            ("close", (size > 0) & (size <= 100)),
            ("medium", (size > 100) & (size <= WIDE)),
            ("wide", size > WIDE),
        )
        if mask.any()
    }


def _rates(t, y):
    """One row per wide-gap game, keeping draws in the expected points."""
    return {
        "games": len(t),
        "tagged": int(t.sum()),
        "favorite_score_tagged": float(y[t].mean()),
        "favorite_score_untagged": float(y[~t].mean()),
        "upsets": int((y == 0).sum()),
        "favorite_wins": int((y == 1).sum()),
        "tag_rate_upset": float(t[y == 0].mean()),
        "tag_rate_favorite_win": float(t[y == 1].mean()),
    }


def _standardized(t, upset, strata):
    """Compare tag frequencies for decisive results on the same mix of games."""
    cells = np.unique(strata, axis=0, return_inverse=True)[1]
    total = np.bincount(cells)
    n = np.bincount(cells, weights=upset)
    valid = (n > 0) & (n < total)
    if not valid.any():
        raise ValueError("No cells with both results")

    def rate(mask):
        hits = np.bincount(cells, weights=t & mask)
        size = np.bincount(cells, weights=mask)
        return float(np.average(hits[valid] / size[valid], weights=total[valid]))

    return {
        "cells": int(valid.sum()),
        "covered": int(total[valid].sum()),
        "decisive": len(t),
        "tag_rate_upset": rate(upset),
        "tag_rate_favorite_win": rate(~upset),
    }


def selection():
    columns = [
        "site",
        "white_elo",
        "black_elo",
        "base_seconds",
        "increment",
        "tagged",
        "flagged",
        "white_score",
    ]
    f = pl.concat(
        [
            load([m], games=True, columns=columns).with_columns(pl.lit(i).alias("month"))
            for i, m in enumerate([*TRAIN, CAL])
        ]
    )
    if f["site"].n_unique() != len(f):
        raise ValueError("Repeated games")
    g = f.filter((pl.col("white_elo") - pl.col("black_elo")).abs() > WIDE)
    t = g["tagged"].to_numpy()
    gap = (g["white_elo"] - g["black_elo"]).to_numpy()
    level = (g["white_elo"] + g["black_elo"]).to_numpy() / 2
    speed = (g["base_seconds"] + 40 * g["increment"]).to_numpy()
    score = g["white_score"].to_numpy()
    y = np.where(gap > 0, score, 1 - score)
    month = g["month"].to_numpy()
    decisive = y != 0.5
    controls = np.column_stack(
        [
            month,
            np.digitize(speed, [180, 480]),
            np.digitize(abs(gap), [401, 601]),
            np.digitize(level, [1400, 1800]),
            np.sign(gap),
        ]
    )
    masks = {
        "all": np.ones(len(g), bool),
        "bullet": speed < 180,
        "blitz": (speed >= 180) & (speed < 480),
        "slower": speed >= 480,
        "without_timeout": ~g["flagged"].to_numpy(),
    }
    masks.update({m: month == i for i, m in enumerate([*TRAIN, CAL])})
    return {
        "games": len(f),
        "wide": {k: _rates(t[m], y[m]) for k, m in masks.items()},
        "standardized": _standardized(t[decisive], y[decisive] == 0, controls[decisive]),
    }


def missed_mates(f, p4, p6):
    """Check legal moves, independent of Stockfish's choice among equally short mates."""
    m = (f["mate_moves"].to_numpy() == 1) & (f["mate_sign"].to_numpy() > 0)
    g = f.filter(m)
    played = []
    for fen, uci in g.select("fen", "played").iter_rows():
        board = chess.Board(fen)
        board.push_uci(uci)
        played.append(board.is_checkmate())
    low = g["stm_clock"].to_numpy() <= 10
    y = g["result"].to_numpy()
    return {
        name: dict(
            rows=int(mask.sum()),
            games=g.filter(mask)["site"].n_unique(),
            played_mate=int(np.asarray(played)[mask].sum()),
            lost=int((y[mask] == 0).sum()),
            score=float(y[mask].mean()),
            v4=float(p4[m][mask].mean()),
            v6=float(p6[m][mask].mean()),
        )
        for name, mask in [("low_clock", low), ("more_time", ~low)]
        if mask.any()
    }


def examples(f, p4, p6):
    """Show SAN and prior clock readings without identifiers or raw positions."""
    y = f["result"].to_numpy()
    confidence = np.maximum(p6, 1 - p6)
    wrong = (p6 > 0.5) & (y == 0)
    out = []
    seen = set()
    for i in np.argsort(-confidence):
        if not wrong[i] or f["site"][int(i)] in seen:
            continue
        row = f.row(int(i), named=True)
        seen.add(row["site"])
        board = chess.Board(row["fen"])
        played = board.parse_uci(row["played"])
        record = dict(
            move=board.fullmove_number,
            side="white" if board.turn else "black",
            clock=row["stm_clock"],
            opponent_clock=row["opp_clock"],
            v4=float(p4[i]),
            v6=float(p6[i]),
            played=board.san(played),
            mates=[board.san(m) for m in board.legal_moves if board.san(m).endswith("#")],
        )
        board.push(played)
        record["mate_replies"] = [
            board.san(m) for m in board.legal_moves if board.san(m).endswith("#")
        ]
        record["capture_replies"] = [
            board.san(m) for m in board.legal_moves if m.to_square == played.to_square
        ]
        out.append(record)
        if len(out) == 3:
            break
    return out


def run(folder):
    f = load([TEST], folder=ROOT / folder).filter(~pl.col("flagged"))
    meta = load([TEST], folder=ROOT / folder, games=True, columns=["site", "flagged"])
    count = len(f)
    f = align(
        f.join(
            meta.rename({"flagged": "timeout"}), on="site", validate="m:1", maintain_order="left"
        )
    )
    if len(f) != count or f["site"].n_unique() != len(meta):
        raise ValueError("Mismatched games")
    bundle = json.loads(OUT.read_text())
    a = tree4(f)
    b = forecasts(bundle, f)[0]
    p5 = v5(json.loads(OUT.with_name("modelV5.json").read_text()), f)[0]
    # Replace both ratings by their mean and recompute v4's derived logistic input.
    neutral = align(
        f.with_columns(
            pl.col("level").alias("stm_rating"),
            pl.col("level").alias("opp_rating"),
            pl.lit(0).alias("gap"),
        )
    )
    a0 = tree4(neutral)
    b0 = forecasts(bundle, neutral)[0]
    out = diagnose(f, a, b)
    gap = f["gap"].to_numpy()
    out["rating_effect"] = {"v4": rating_effect(gap, a, a0), "v6": rating_effect(gap, b, b0)}
    out["mates"] = missed_mates(f, a, b)
    out["examples"] = examples(f, a, b)
    group = np.unique(f["site"].to_numpy(), return_inverse=True)[1]
    y = f["result"].to_numpy()
    tag = f["tagged"].to_numpy()
    for name, m in (("tagged", tag), ("untagged", ~tag)):
        out[name]["ablations"] = {
            key: _quality(group[m], y[m], p[m], q[m], m.sum())
            for key, p, q in (
                ("neutral_v4_vs_v6", a0, b0),
                ("v4_remove_gap", a, a0),
                ("v6_remove_gap", b, b0),
                ("v4_vs_v5", a, p5),
            )
        }
    return out


def main():
    out = {"selection": selection()}
    for key, folder in [
        ("october6", "d6-k10-n500"),
        ("october12", "d12-k10-n100"),
        ("classical12", "d12-k10-n100-classical"),
    ]:
        out[key] = run(folder)
        print(key, out[key]["tagged"]["overall"], flush=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / "diagnosis.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
