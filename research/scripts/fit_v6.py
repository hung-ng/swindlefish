"""Fit all v6 trees from games selected before inspection of analysis tags."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import polars as pl
from fit_v5 import classifier
from sample_v6 import CAL, COUNT, ROOT, TRAIN, WINDOWS
from sklearn.ensemble import HistGradientBoostingClassifier

from swindlefish.winprob.fit import fit
from swindlefish.winprob.trees import export_model
from swindlefish.winprob.v5 import CLOCK, MONOTONE, base_logits, evaluate
from swindlefish.winprob.v6 import BOARD, calibrate_logit, calibrate_score

OUT = Path("app/src/model/modelV6.json")
DATA = ROOT / f"d6-k2-n{COUNT}"


def load(months, *, games=False, columns=None, folder=DATA, windows=WINDOWS):
    files = [
        folder / f"{m}-{i}{'.games' if games else ''}.parquet"
        for m in months
        for i in range(windows)
    ]
    return pl.concat([pl.read_parquet(f, columns=columns) for f in files], how="vertical_relaxed")


def turns(g):
    """Expand every game from Black's first decision up to its possible last flag."""
    clocks = g["clock"]
    n = clocks.list.len().to_numpy().astype(int)
    flags = g["flagged"].to_numpy()
    lengths = n - 1 + flags
    end = lengths.cumsum()
    idx = np.repeat(np.arange(len(g)), lengths)
    ply = np.arange(len(idx)) + 1 - np.repeat(end - lengths, lengths)
    offset = np.repeat(n.cumsum() - n, lengths)
    readings = clocks.explode(empty_as_null=False).to_numpy()
    base = g["base_seconds"].to_numpy()[idx]
    own = np.where(ply == 1, base, readings[offset + ply - 2])
    opp = readings[offset + ply - 1]
    level = (g["white_elo"].to_numpy() + g["black_elo"].to_numpy()) / 2
    return pl.DataFrame(
        dict(
            stm_clock=own,
            opp_clock=opp,
            base_seconds=base,
            increment=g["increment"].to_numpy()[idx],
            ply=ply,
            level=level[idx],
            flagged=ply == n[idx],
        )
    )


def flag_model(games):
    # Keep all flags and one in sixteen non-flags. Inverse inclusion weights
    # recover the true risk without putting every turn into memory at once.
    rng = np.random.default_rng(6001)
    blocks = []
    n = positive = 0
    for batch in games.iter_slices(4000):
        rows = turns(batch)
        target = rows["flagged"].to_numpy()
        n += len(rows)
        positive += int(target.sum())
        blocks.append(rows.filter(target | (rng.random(len(rows)) < 1 / 16)))
    sample = pl.concat(blocks)
    y = sample["flagged"].to_numpy()
    model = HistGradientBoostingClassifier(
        learning_rate=0.08,
        max_iter=95,
        max_leaf_nodes=23,
        min_samples_leaf=180,
        early_stopping=False,
        l2_regularization=12,
        random_state=6,
        monotonic_cst=[-1, 1, 0, 0, 0, 0],
    )
    model.fit(sample.select(CLOCK).to_numpy(), y, sample_weight=np.where(y, 1.0, 16.0))
    return export_model(model, CLOCK, digits=10), dict(turns=n, flags=positive, sampled=len(y))


def pregame(games):
    gap = (games["white_elo"] - games["black_elo"]).to_numpy() / 400
    fast = (games["base_seconds"] + 40 * games["increment"]).to_numpy() < 180
    coef, bias = fit(np.c_[gap, gap * fast, fast], games["white_score"].to_numpy())
    return dict(intercept=float(bias), coefficients=coef.tolist(), games=len(games))


def calibration(bundle, frame, decisions):
    played = frame.filter(~pl.col("flagged"))
    score = calibrate_score(played, base_logits(bundle["score"], played))
    draw = calibrate_logit(evaluate(bundle["draw"], played), played["result"].to_numpy() == 0.5)
    # Limit the peak memory of the tree evaluator on full clock records.
    flags = np.concatenate(
        [evaluate(bundle["flag"], part) for part in decisions.iter_slices(100000)]
    )
    risk = calibrate_logit(flags, decisions["flagged"].to_numpy())
    return dict(score=score, draw=draw, flag=risk)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    train, valid = ([TRAIN[0]], TRAIN[1]) if args.pilot else (TRAIN, CAL)
    games = load(train, games=True)
    cal = load([valid], games=True)
    if games["site"].n_unique() != len(games) or cal["site"].n_unique() != len(cal):
        raise ValueError("Repeated game")
    if not set(games["site"]).isdisjoint(cal["site"]):
        raise ValueError("Overlap")
    frame = load(train, columns=[*BOARD, "result", "flagged", "site"]).filter(~pl.col("flagged"))
    if set(frame["site"]) != set(games["site"]):
        raise ValueError("Incomplete positions")
    stats = {
        "games": len(games),
        "tagged": games["tagged"].sum(),
        "played": len(frame),
        "calibration_games": len(cal),
    }
    print(stats, flush=True)
    bundle = {"opening": pregame(games)}
    bundle["flag"], stats["clock"] = flag_model(games)
    print(stats["clock"], flush=True)
    del games
    y = frame["result"].to_numpy()
    bundle["draw"] = classifier(frame, BOARD, y == 0.5, 10 if args.pilot else 140, 31, {}, 240)
    print("draw ready", flush=True)
    bundle["score"] = classifier(
        frame, BOARD, y, 15 if args.pilot else 300, 95, MONOTONE | {"gap": 1}, 360
    )
    print("score ready", flush=True)
    del frame
    bundle["lichess"] = calibration(bundle, load([valid]), turns(cal))
    bundle["chesscom"] = calibration(
        bundle,
        pl.read_parquet("data/v5/chess-fit.parquet"),
        pl.read_parquet("data/v5/chess-fit.turns.parquet"),
    )
    dest = ROOT / "pilot.json" if args.pilot else OUT
    dest.write_text(json.dumps(bundle, separators=(",", ":"), allow_nan=False))
    stats.update(bytes=dest.stat().st_size, sha256=hashlib.sha256(dest.read_bytes()).hexdigest())
    print(stats, flush=True)
    if not args.pilot:
        (ROOT / "fit.json").write_text(json.dumps(stats, indent=2) + "\n")


if __name__ == "__main__":
    main()
