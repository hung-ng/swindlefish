"""Curve v4: turn whole-game files into position rows with history features.

For each `games_v4/*.parquet` file, samples up to `--per-game` eligible plies per
game (`history.sample_plies`, seed 0) and writes their features
(`history.FEATURE_NAMES`), the result, and two reference logits on the same rows:

- `v34_logit`: the guarded v3.4 curve from `data/v34_report.json`;
- `v2_logit`: the aligned v2 refit from the same report (its baseline).

Usage:
    uv run python research/scripts/build_history_rows.py --games 'data/games_v4/*_p05.parquet' \
        --per-game 16 --out-dir data/rows_v4
"""

from __future__ import annotations

import argparse
import glob
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import polars as pl

from swindlefish.winprob.fit import build_features, predict_guarded
from swindlefish.winprob.history import (
    EVAL_CLAMP_CP,
    FEATURE_NAMES,
    eligible_plies,
    game_rows,
    sample_plies,
)

REPORT = Path("data/v34_report.json")
SAMPLE_SEED = 0


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(p, 1e-12, 1 - 1e-12)
    return np.log(p / (1 - p))


def reference_logits(frame: pl.DataFrame, report: dict) -> tuple[np.ndarray, np.ndarray]:
    eval_cp = frame["eval_scalar"].to_numpy().astype(np.float64)
    args = (
        eval_cp,
        frame["stm_rating"].to_numpy().astype(np.float64),
        frame["opp_rating"].to_numpy().astype(np.float64),
        frame["stm_clock"].to_numpy().astype(np.float64),
        frame["opp_clock"].to_numpy().astype(np.float64),
        frame["is_mate"].to_numpy().astype(bool),
    )
    cand = report["candidate"]
    x34 = build_features(
        *args,
        feature_set=report["chosen"],
        base_seconds=frame["base_seconds"].to_numpy().astype(np.float64),
        increment=frame["increment"].to_numpy().astype(np.float64),
    )
    p34 = predict_guarded(
        x34, np.asarray(cand["coefficients"]), cand["intercept"], report["chosen"]
    )
    base = report["baseline"]
    x2 = build_features(*args, feature_set="v2")
    z2 = base["intercept"] + x2 @ np.asarray(base["coefficients"])
    return _logit(p34), z2


def mate_level_rows(frame: pl.DataFrame, report: dict) -> pl.DataFrame:
    """Each row with its mate replaced by the non-mate eval at the clamp on the same
    side, the position `trees.guard_mate` compares a mate against. Only the
    eval-dependent columns change, and `v34_logit` is recomputed for the new eval."""
    level = (np.sign(frame["eval_scalar"].to_numpy()) * EVAL_CLAMP_CP).astype(np.int64)
    columns = [
        pl.Series("eval_scalar", level).cast(frame["eval_scalar"].dtype),
        pl.lit(0).cast(frame["is_mate"].dtype).alias("is_mate"),
        pl.Series("ev_cp", level).cast(frame["ev_cp"].dtype),
        pl.lit(0).cast(frame["mate_sign"].dtype).alias("mate_sign"),
    ]
    if "mate_moves" in frame.columns:
        columns.append(pl.lit(float("nan")).cast(frame["mate_moves"].dtype).alias("mate_moves"))
    level_frame = frame.with_columns(columns)
    v34, _ = reference_logits(level_frame, report)
    return level_frame.with_columns(pl.Series("v34_logit", v34))


def out_names(paths: list[str]) -> dict[str, str]:
    """Output file name for each input. Inputs that share a name (`a/shard0`, `b/shard0`)
    are prefixed with their folder, so none overwrites another."""
    names = [Path(p).name for p in paths]
    return {
        p: (
            f"{Path(p).parent.name}_{Path(p).name}"
            if names.count(Path(p).name) > 1
            else Path(p).name
        )
        for p in paths
    }


PREGAME = Path("data/chesscom/pregame.json")


def validate_sources(frame):
    """A legacy month override must never turn Chess.com into Lichess data."""
    chesscom = pl.col("site").str.contains(r"(?i)^(?:https?://)?(?:[a-z0-9-]+\.)*chess\.com(?:/|$)")
    if frame.select((chesscom & (pl.col("month") != "chesscom").fill_null(True)).any()).item():
        raise ValueError("Chess.com game with an incorrect source label")


def with_pregame_ratings(games):
    """Drop chess.com games without both players' previous ratings."""
    validate_sources(games)
    if "chesscom" not in games["month"]:
        return games
    ratings = json.loads(PREGAME.read_text())
    white, black = [], []
    for site, month, w, b in games.select("site", "month", "white_elo", "black_elo").iter_rows():
        if month == "chesscom":
            pre = ratings.get(site, {})
            w, b = pre.get("white"), pre.get("black")
        white.append(w)
        black.append(b)
    return games.with_columns(pl.Series("white_elo", white), pl.Series("black_elo", black)).filter(
        (pl.col("white_elo") > 0) & (pl.col("black_elo") > 0)
    )


def build_file(path: str, per_game: int, out_path: str) -> dict:
    started = time.monotonic()
    games = with_pregame_ratings(pl.read_parquet(path))
    if not games.height:
        raise ValueError(f"No games with pre-game ratings in {path}")
    columns: dict[str, list] = {}
    sites: list[str] = []
    months: list[str] = []
    phases: list[float] = []
    time_classes: list[str] = []
    for game in games.iter_rows(named=True):
        plies = eligible_plies(game["eval_cp"], game["mate_in"])
        plies = sample_plies(plies, site=game["site"], n=per_game, seed=SAMPLE_SEED)
        if not plies:
            continue
        rows = game_rows(game, plies)
        for name, values in rows.items():
            columns.setdefault(name, []).extend(values)
        sites.extend([game["site"]] * len(plies))
        # Per game: a re-scored or chess.com shard mixes months.
        months.extend([game["month"]] * len(plies))
        phases.extend([float(game["phase"])] * len(plies))
        if "time_class" in game:
            time_classes.extend([game["time_class"]] * len(plies))
    frame = pl.DataFrame(columns).with_columns(
        pl.Series("site", sites),
        pl.lit(True).alias("pregame_ratings"),
        pl.Series("month", months, dtype=pl.String),
        pl.Series("phase", phases, dtype=pl.Float32),
    )
    if time_classes:
        frame = frame.with_columns(pl.Series("time_class", time_classes))
    report = json.loads(REPORT.read_text())
    v34, v2 = reference_logits(frame, report)
    frame = frame.with_columns(
        pl.Series("v34_logit", v34),
        pl.Series("v2_logit", v2),
        *(pl.col(name).cast(pl.Float32) for name in FEATURE_NAMES),
    )
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(out, compression="zstd")
    return {
        "file": path,
        "rows": frame.height,
        "games": games.height,
        "seconds": round(time.monotonic() - started, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--games", required=True, help="space-separated globs of games_v4 parquet files"
    )
    parser.add_argument("--per-game", type=int, default=8)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--skip-existing", action="store_true")
    args = parser.parse_args()
    paths = sorted(p for part in args.games.split() for p in glob.glob(part))
    outs = {p: str(Path(args.out_dir) / name) for p, name in out_names(paths).items()}
    if args.skip_existing:
        paths = [p for p in paths if not Path(outs[p]).exists()]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(build_file, p, args.per_game, outs[p]) for p in paths]
        for future in futures:
            print(json.dumps(future.result()), file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
