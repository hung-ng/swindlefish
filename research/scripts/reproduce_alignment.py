"""Plan 001 step 1: reproduce ADR 022's headline numbers with the fixed extractor.

ADR 022 measured two numbers by shifting the version 1 corpus's evals one row within
each game: the aligned fourteen-feature refit (0.58002 held-out log-loss) and the
shipped coefficients served on decision-time evals (0.58242). This script
re-extracts the same 2025-01 boundary with the fixed extractor and measures both
again. The tolerances are fixed by the plan, not here: ±0.0005 each.

Two subcommands:

    extract  stream 2025-01 through `scripts.extract_dataset.build`, unchanged, while
             counting the games the new filters skip and guarding disk and memory.
    report   score both numbers on the new corpus, re-run ADR 022's own procedure on
             the version 1 corpus as a pipeline check, cross-check alignment on games
             present in both, count base-0 rows, and write a JSON report.

Usage:
    uv run python research/scripts/reproduce_alignment.py extract \\
        --out data/positions_v2_2025-01.parquet
    uv run python research/scripts/reproduce_alignment.py report \\
        --new data/positions_v2_2025-01.parquet \\
        --old ../swindlefish/data/positions.parquet \\
        --shipped ../swindlefish/data/winprob_fit.json \\
        --out data/v3_step1_report.json
"""

from __future__ import annotations

import argparse
import json
import resource
import shutil
import sys
import time
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import polars as pl

from scripts import extract_dataset
from scripts.regional_calibration import regional_report
from swindlefish.data.extract import parse_headers
from swindlefish.winprob.fit import (
    build_features,
    fit_monotone,
    log_loss,
    max_calibration_error,
    predict,
    reliability,
    split_by_game,
)

# Plan 001, step 1. Fixed before this script saw the new corpus.
ADR022_ALIGNED_REFIT = 0.58002
ADR022_SHIPPED_SERVED = 0.58242
TOLERANCE = 0.0005

# Plan 001, abort conditions.
MIN_FREE_DISK_BYTES = 20 * 1024**3
MAX_RSS_BYTES = 4 * 1024**3

# ADR 018 regional bars, as restated in Plan 001 gate G3.
REGION_BARS_PP = {
    "winning_scramble": 5.0,
    "mate_against": 2.0,
    "mate_for": 2.0,
    "unsaturated": 0.5,
    "saturated_non_mate": 1.0,
}

_ELIGIBLE_TERMINATIONS = {"Normal", "Time forfeit"}
_RESULTS = {"1-0", "0-1", "1/2-1/2"}


# --- Extraction -------------------------------------------------------------------


def new_filter_skip(game_text: str) -> str | None:
    """Which of the new extractor filters drops a game the old extractor kept.

    The old extractor accepted any game with a result tag, integer ratings, a
    `base+increment` time control and at least one `[%eval]`. Among those games,
    return `"termination"` when the new termination filter drops it, else `"bot"`
    when the new BOT filter drops it, else None. The order matches the extractor's,
    so a BOT game with an ineligible termination counts as a termination skip.
    """
    headers = parse_headers(game_text)
    if headers.get("Result", "") not in _RESULTS:
        return None
    try:
        int(headers["WhiteElo"])
        int(headers["BlackElo"])
    except (KeyError, ValueError):
        return None
    if extract_dataset._parse_time_control(headers.get("TimeControl", "")) is None:
        return None
    if "[%eval" not in game_text:
        return None
    if headers.get("Termination", "") not in _ELIGIBLE_TERMINATIONS:
        return "termination"
    for key in ("WhiteTitle", "BlackTitle"):
        if headers.get(key, "").strip().upper() == "BOT":
            return "bot"
    return None


def _peak_rss_bytes() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux kilobytes.
    return int(peak if sys.platform == "darwin" else peak * 1024)


class ResourceLimitExceeded(RuntimeError):
    """Raised mid-stream when a plan abort condition trips."""


@dataclass
class SkipObserver:
    """Wraps the game stream: counts new-filter skips and enforces the abort limits."""

    disk_path: Path
    check_every: int = 2_000
    max_rss_bytes: int = MAX_RSS_BYTES
    min_free_disk_bytes: int = MIN_FREE_DISK_BYTES
    games: int = 0
    skips: Counter = field(default_factory=Counter)
    skipped_terminations: Counter = field(default_factory=Counter)
    skipped_eval_comments: Counter = field(default_factory=Counter)
    peak_rss_bytes: int = 0
    min_free_disk_seen: int | None = None

    def check_limits(self) -> None:
        self.peak_rss_bytes = _peak_rss_bytes()
        if self.peak_rss_bytes > self.max_rss_bytes:
            raise ResourceLimitExceeded(
                f"resident memory {self.peak_rss_bytes / 1024**3:.2f} GB above limit"
            )
        free = shutil.disk_usage(self.disk_path).free
        if self.min_free_disk_seen is None or free < self.min_free_disk_seen:
            self.min_free_disk_seen = free
        if free < self.min_free_disk_bytes:
            raise ResourceLimitExceeded(f"free disk {free / 1024**3:.1f} GB below limit")

    def wrap(self, games: Iterator[str]) -> Iterator[str]:
        for game_text in games:
            self.games += 1
            reason = new_filter_skip(game_text)
            if reason is not None:
                self.skips[reason] += 1
                self.skipped_eval_comments[reason] += game_text.count("[%eval")
                if reason == "termination":
                    self.skipped_terminations[parse_headers(game_text).get("Termination", "")] += 1
            if self.games % self.check_every == 0:
                self.check_limits()
            yield game_text


def observed_build(
    source: str,
    limit_positions: int,
    out_path: Path,
    flush_every: int,
    observer: SkipObserver,
) -> dict:
    """Run `extract_dataset.build` unchanged, with its game stream routed through
    `observer`. The rows and the stopping boundary are exactly `build`'s."""
    original = extract_dataset.iter_games
    extract_dataset.iter_games = lambda src: observer.wrap(original(src))
    try:
        stats = extract_dataset.build(source, limit_positions, out_path, flush_every)
    finally:
        extract_dataset.iter_games = original
    observer.check_limits()
    return stats


def cmd_extract(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(out.parent).free
    print(f"free disk {free / 1024**3:.1f} GB", file=sys.stderr)
    if free < MIN_FREE_DISK_BYTES:
        print("ABORT: free disk below 20 GB", file=sys.stderr)
        return 2

    observer = SkipObserver(disk_path=out.parent)
    started = time.monotonic()
    try:
        stats = observed_build(args.source, args.limit_positions, out, args.flush_every, observer)
    except ResourceLimitExceeded as exc:
        print(f"ABORT: {exc}", file=sys.stderr)
        return 2
    seconds = time.monotonic() - started

    summary = {
        "source": args.source,
        "limit_positions": args.limit_positions,
        "out": str(out),
        **stats,
        "observed_games": observer.games,
        "skips": dict(observer.skips),
        "skipped_terminations": dict(observer.skipped_terminations),
        "skipped_eval_comments": dict(observer.skipped_eval_comments),
        "peak_rss_bytes": observer.peak_rss_bytes,
        "min_free_disk_bytes": observer.min_free_disk_seen,
        "wall_seconds": seconds,
    }
    sidecar = out.with_suffix(".extract.json")
    sidecar.write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return 0


# --- Measurement ------------------------------------------------------------------


def realign_v1(frame: pl.DataFrame) -> pl.DataFrame:
    """ADR 022's realignment of a version 1 corpus, as its probe ran it.

    A version 1 row at ply p carries the eval written after move p, from the mover's
    point of view. The decision-time eval is the previous row's eval, negated, and
    exists only when that previous row is ply p-1 of the same game.
    """
    frame = frame.sort(["game_id", "ply"])
    frame = frame.with_columns(
        prev_eval=pl.col("eval_cp").shift(1).over("game_id"),
        prev_mate=pl.col("is_mate").shift(1).over("game_id"),
        prev_ply=pl.col("ply").shift(1).over("game_id"),
    )
    return frame.filter(pl.col("prev_ply") == pl.col("ply") - 1).with_columns(
        pre_eval=-pl.col("prev_eval"), pre_mate=pl.col("prev_mate")
    )


def _features(frame: pl.DataFrame, eval_col: str, mate_col: str) -> np.ndarray:
    def col(name: str) -> np.ndarray:
        return frame[name].to_numpy().astype(np.float64)

    return build_features(
        col(eval_col),
        col("stm_rating"),
        col("opp_rating"),
        col("stm_clock"),
        col("opp_clock"),
        frame[mate_col].cast(pl.Boolean).to_numpy(),
    )


def score(
    frame: pl.DataFrame,
    eval_col: str,
    mate_col: str,
    shipped_coefficients: np.ndarray,
    shipped_intercept: float,
) -> dict:
    """Shipped coefficients served and an aligned `fit_monotone` refit, held out by game.

    `frame[eval_col]` must already be the decision-time eval. Regional residuals are
    computed on a frame whose `eval_cp`/`is_mate` are those decision-time columns.
    """
    y = frame["result"].to_numpy().astype(np.float64)
    train, test = split_by_game(frame["game_id"].to_numpy(), 0.2, 0)
    features = _features(frame, eval_col, mate_col)

    p_shipped = predict(features, shipped_coefficients, shipped_intercept)
    started = time.monotonic()
    coefficients, intercept = fit_monotone(features[train], y[train])
    fit_seconds = time.monotonic() - started
    p_refit = predict(features, coefficients, intercept)

    test_frame = frame.filter(pl.Series(test)).with_columns(
        eval_cp=pl.col(eval_col), is_mate=pl.col(mate_col)
    )

    def block(p: np.ndarray) -> dict:
        curve = reliability(y[test], p[test])
        regions = {
            s.name: {
                "n": s.n,
                "pred": s.mean_predicted,
                "actual": s.mean_actual,
                "residual_pp": s.residual_pp,
            }
            for s in regional_report(test_frame, p[test])
        }
        return {
            "log_loss": log_loss(y[test], p[test]),
            "worst_decile_pp": max_calibration_error(curve),
            "deciles": [{"pred": pr, "obs": ob, "n": n} for pr, ob, n in curve],
            "regions": regions,
            "region_bars": {
                name: {
                    "bar_pp": bar,
                    "abs_residual_pp": abs(regions[name]["residual_pp"]),
                    "pass": abs(regions[name]["residual_pp"]) <= bar,
                }
                for name, bar in REGION_BARS_PP.items()
                if name in regions
            },
        }

    return {
        "rows": frame.height,
        "games": int(frame["game_id"].n_unique()),
        "train_rows": int(train.sum()),
        "test_rows": int(test.sum()),
        "test_games": int(np.unique(frame["game_id"].to_numpy()[test]).size),
        "shipped_served": block(p_shipped),
        "aligned_refit": {
            **block(p_refit),
            "coefficients": coefficients.tolist(),
            "intercept": float(intercept),
            "fit_seconds": fit_seconds,
        },
    }


def tolerance_verdict(measured: float, reference: float, tolerance: float = TOLERANCE) -> dict:
    delta = measured - reference
    return {
        "measured": measured,
        "reference": reference,
        "delta": delta,
        "tolerance": tolerance,
        # The slack only absorbs float error at the bar (0.58052 - 0.58002 > 0.0005).
        "pass": abs(delta) <= tolerance + 1e-12,
    }


# --- Alignment cross-check ---------------------------------------------------------

_FINGERPRINT_PLIES = 12


def game_fingerprints(frame: pl.DataFrame) -> pl.DataFrame:
    """One row per game keyed on facts both corpus versions record identically.

    Clocks are pre-move in both versions, so the clock sequence over plies 1..12
    plus ratings, time control and result identifies a game across corpora. White's
    rating is the side-to-move rating on even plies.
    """
    head = frame.filter((pl.col("ply") >= 1) & (pl.col("ply") <= _FINGERPRINT_PLIES))
    white = pl.col("ply") % 2 == 0
    return (
        head.sort(["game_id", "ply"])
        .with_columns(
            white_elo=pl.when(white).then(pl.col("stm_rating")).otherwise(pl.col("opp_rating")),
            black_elo=pl.when(white).then(pl.col("opp_rating")).otherwise(pl.col("stm_rating")),
            white_score=pl.when(white).then(pl.col("result")).otherwise(1 - pl.col("result")),
            token=pl.format(
                "{}:{}:{}",
                pl.col("ply"),
                pl.col("stm_clock").round(0),
                pl.col("opp_clock").round(0),
            ),
        )
        .group_by("game_id", maintain_order=True)
        .agg(
            pl.col("white_elo").first(),
            pl.col("black_elo").first(),
            pl.col("white_score").first(),
            pl.col("base_seconds").first(),
            pl.col("increment").first(),
            pl.col("token").str.join(" ").alias("clocks"),
            pl.len().alias("n_head"),
        )
        .filter(pl.col("n_head") == _FINGERPRINT_PLIES)
        .drop("n_head")
    )


def match_games(old: pl.DataFrame, new: pl.DataFrame) -> pl.DataFrame:
    """`(old_game_id, new_game_id)` pairs whose fingerprint is unique in both corpora."""
    keys = ["white_elo", "black_elo", "white_score", "base_seconds", "increment", "clocks"]

    def unique(fp: pl.DataFrame) -> pl.DataFrame:
        return fp.filter(pl.len().over(keys) == 1)

    a = unique(game_fingerprints(old)).rename({"game_id": "old_game_id"})
    b = unique(game_fingerprints(new)).rename({"game_id": "new_game_id"})
    return a.join(b, on=keys, how="inner").select("old_game_id", "new_game_id").sort("new_game_id")


def shifted_pairs(old: pl.DataFrame, new: pl.DataFrame, pairs: pl.DataFrame) -> pl.DataFrame:
    """Join new ply p with old ply p-1 for each matched game."""
    o = old.join(pairs, left_on="game_id", right_on="old_game_id").select(
        pl.col("new_game_id"),
        (pl.col("ply") + 1).alias("ply"),
        pl.col("ply").alias("old_ply"),
        pl.col("eval_cp").alias("old_eval_cp"),
        pl.col("is_mate").alias("old_is_mate"),
    )
    n = new.join(pairs, left_on="game_id", right_on="new_game_id").select(
        pl.col("game_id").alias("new_game_id"),
        "ply",
        pl.col("eval_cp").alias("new_eval_cp"),
        pl.col("is_mate").alias("new_is_mate"),
    )
    return (
        n.join(o, on=["new_game_id", "ply"], how="inner")
        .with_columns(
            flipped=(pl.col("new_eval_cp") == -pl.col("old_eval_cp"))
            & (pl.col("new_is_mate") == pl.col("old_is_mate"))
        )
        .sort(["new_game_id", "ply"])
    )


def cross_check(old: pl.DataFrame, new: pl.DataFrame, n_games: int = 3) -> dict:
    pairs = match_games(old, new)
    joined = shifted_pairs(old, new, pairs)
    shown_ids = pairs["new_game_id"].head(n_games).to_list()
    shown = []
    for gid in shown_ids:
        g = joined.filter(pl.col("new_game_id") == gid)
        old_gid = int(pairs.filter(pl.col("new_game_id") == gid)["old_game_id"][0])
        shown.append(
            {
                "new_game_id": int(gid),
                "old_game_id": old_gid,
                "plies_compared": g.height,
                "plies_flipped": int(g["flipped"].sum()),
                "first_rows": g.head(6)
                .select("ply", "new_eval_cp", "old_ply", "old_eval_cp", "flipped")
                .to_dicts(),
            }
        )
    return {
        "matched_games": pairs.height,
        "rows_compared": joined.height,
        "rows_flipped": int(joined["flipped"].sum()),
        "games": shown,
    }


# --- Base-0 count --------------------------------------------------------------------


def base_zero_counts(frame: pl.DataFrame) -> dict:
    zero = frame.filter(pl.col("base_seconds") == 0)
    return {
        "rows": zero.height,
        "games": int(zero["game_id"].n_unique()),
        "share_of_rows": zero.height / frame.height if frame.height else 0.0,
        "time_controls": zero.group_by("increment")
        .agg(pl.col("game_id").n_unique().alias("games"))
        .sort("increment")
        .to_dicts(),
    }


def cmd_report(args: argparse.Namespace) -> int:
    shipped = json.loads(Path(args.shipped).read_text())
    coef = np.asarray(shipped["coefficients"], dtype=np.float64)
    intercept = float(shipped["intercept"])

    new = pl.read_parquet(args.new)
    versions = new["schema_version"].unique().to_list()
    if versions != [extract_dataset.DATASET_SCHEMA_VERSION]:
        raise SystemExit(f"{args.new}: schema_version {versions}, expected version 2 only")
    old = pl.read_parquet(args.old)
    if "schema_version" in old.columns:
        raise SystemExit(f"{args.old}: expected a version 1 corpus")

    report: dict = {"inputs": {"new": args.new, "old": args.old, "shipped": args.shipped}}
    extract_sidecar = Path(args.new).with_suffix(".extract.json")
    if extract_sidecar.exists():
        report["extraction"] = json.loads(extract_sidecar.read_text())

    print("scoring new corpus", file=sys.stderr)
    new_scores = score(new, "eval_cp", "is_mate", coef, intercept)
    report["new_corpus"] = new_scores
    report["verdicts"] = {
        "aligned_refit": tolerance_verdict(
            new_scores["aligned_refit"]["log_loss"], ADR022_ALIGNED_REFIT
        ),
        "shipped_served": tolerance_verdict(
            new_scores["shipped_served"]["log_loss"], ADR022_SHIPPED_SERVED
        ),
    }
    report["new_corpus_terminations"] = (
        new.group_by("termination")
        .agg(pl.len().alias("rows"), pl.col("game_id").n_unique().alias("games"))
        .sort("termination")
        .to_dicts()
    )

    if not args.skip_old:
        print("re-running ADR 022's procedure on the version 1 corpus", file=sys.stderr)
        aligned_old = realign_v1(old)
        report["old_corpus_adr022_rerun"] = score(
            aligned_old, "pre_eval", "pre_mate", coef, intercept
        )

    print("cross-checking alignment", file=sys.stderr)
    report["alignment_cross_check"] = cross_check(old, new)
    report["base_zero"] = {"new": base_zero_counts(new), "old": base_zero_counts(old)}

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(json.dumps({"verdicts": report["verdicts"]}, indent=2))
    print(f"written to {out}", file=sys.stderr)
    return 0


# --- Gap diagnosis -------------------------------------------------------------------


def common_split_masks(
    old_aligned: pl.DataFrame, new: pl.DataFrame, pairs: pl.DataFrame
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Both corpora restricted to matched games, each with an `is_test` column taken
    from the version 1 corpus's own seed-0 split, so both sides hold out the same games.
    """
    _, old_test = split_by_game(old_aligned["game_id"].to_numpy(), 0.2, 0)
    old_test_ids = set(np.unique(old_aligned["game_id"].to_numpy()[old_test]).tolist())
    mapping = pairs.with_columns(is_test=pl.col("old_game_id").is_in(list(old_test_ids)))
    old_m = old_aligned.join(
        mapping.select("old_game_id", "is_test"), left_on="game_id", right_on="old_game_id"
    )
    new_m = new.join(
        mapping.select("new_game_id", "is_test"), left_on="game_id", right_on="new_game_id"
    )
    return old_m, new_m


def score_on_mask(
    frame: pl.DataFrame,
    eval_col: str,
    mate_col: str,
    test: np.ndarray,
    shipped_coefficients: np.ndarray,
    shipped_intercept: float,
    refit: bool = True,
) -> dict:
    y = frame["result"].to_numpy().astype(np.float64)
    features = _features(frame, eval_col, mate_col)
    p = predict(features, shipped_coefficients, shipped_intercept)
    out = {
        "rows": frame.height,
        "test_rows": int(test.sum()),
        "shipped_served_log_loss": log_loss(y[test], p[test]),
    }
    if refit:
        c, b = fit_monotone(features[~test], y[~test])
        out["aligned_refit_log_loss"] = log_loss(y[test], predict(features, c, b)[test])
    return out


def split_noise(
    frame: pl.DataFrame,
    eval_col: str,
    mate_col: str,
    coef: np.ndarray,
    intercept: float,
    seeds: range,
) -> dict:
    """Shipped-served held-out log-loss across split seeds: how much the 20% draw moves it."""
    y = frame["result"].to_numpy().astype(np.float64)
    p = predict(_features(frame, eval_col, mate_col), coef, intercept)
    gid = frame["game_id"].to_numpy()
    values = [log_loss(y[te], p[te]) for _, te in (split_by_game(gid, 0.2, s) for s in seeds)]
    return {
        "seeds": list(seeds),
        "log_loss": values,
        "mean": float(np.mean(values)),
        "sd": float(np.std(values, ddof=1)),
        "min": float(np.min(values)),
        "max": float(np.max(values)),
    }


def cmd_diagnose(args: argparse.Namespace) -> int:
    shipped = json.loads(Path(args.shipped).read_text())
    coef = np.asarray(shipped["coefficients"], dtype=np.float64)
    intercept = float(shipped["intercept"])
    new = pl.read_parquet(args.new)
    old = pl.read_parquet(args.old)
    old_aligned = realign_v1(old)
    pairs = match_games(old, new)

    old_m, new_m = common_split_masks(old_aligned, new, pairs)
    print("scoring both corpora on the common split", file=sys.stderr)
    common = {
        "matched_games": pairs.height,
        "old_aligned_matched": score_on_mask(
            old_m, "pre_eval", "pre_mate", old_m["is_test"].to_numpy(), coef, intercept
        ),
        "new_matched": score_on_mask(
            new_m, "eval_cp", "is_mate", new_m["is_test"].to_numpy(), coef, intercept
        ),
    }

    # Rows in matched games that one version has and the other does not.
    old_keys = old_m.join(pairs, left_on="game_id", right_on="old_game_id").select(
        pl.col("new_game_id").alias("game_id"), "ply"
    )
    new_keys = new_m.select("game_id", "ply")
    new_only = new_keys.join(old_keys, on=["game_id", "ply"], how="anti")
    old_only = old_keys.join(new_keys, on=["game_id", "ply"], how="anti")
    last_ply = new.group_by("game_id").agg(pl.col("ply").max().alias("ply"))
    row_diff = {
        "new_only_rows_in_matched_games": new_only.height,
        "new_only_rows_that_are_the_game_last_row": new_only.join(
            last_ply, on=["game_id", "ply"], how="semi"
        ).height,
        "old_only_rows_in_matched_games": old_only.height,
        "new_games_unmatched": int(new["game_id"].n_unique()) - pairs.height,
        "old_games_unmatched": int(old_aligned["game_id"].n_unique()) - pairs.height,
    }

    # The shipped coefficients were trained on the version 1 corpus's seed-0 training
    # games. Under the new numbering, some of those games land in the new test set.
    _, old_test = split_by_game(old_aligned["game_id"].to_numpy(), 0.2, 0)
    old_train_ids = set(np.unique(old_aligned["game_id"].to_numpy()[~old_test]).tolist())
    _, new_test = split_by_game(new["game_id"].to_numpy(), 0.2, 0)
    new_test_ids = np.unique(new["game_id"].to_numpy()[new_test])
    in_test = pairs.filter(pl.col("new_game_id").is_in(new_test_ids.tolist()))
    leakage = {
        "new_test_games": int(new_test_ids.size),
        "new_test_games_matched": in_test.height,
        "new_test_games_in_shipped_training": int(
            in_test["old_game_id"].is_in(list(old_train_ids)).sum()
        ),
    }

    print("measuring split noise", file=sys.stderr)
    seeds = range(args.seeds)
    noise = {
        "old_aligned": split_noise(old_aligned, "pre_eval", "pre_mate", coef, intercept, seeds),
        "new": split_noise(new, "eval_cp", "is_mate", coef, intercept, seeds),
    }

    report_path = Path(args.report)
    report = json.loads(report_path.read_text())
    report["gap_diagnosis"] = {
        "common_split": common,
        "row_differences": row_diff,
        "shipped_training_overlap": leakage,
        "split_noise_shipped_served": noise,
    }
    report_path.write_text(json.dumps(report, indent=2))
    print(json.dumps(report["gap_diagnosis"], indent=2, default=str)[:4000])
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    ex = sub.add_parser("extract", help="re-extract with the fixed extractor")
    ex.add_argument("--source", default=extract_dataset.DEFAULT_SOURCE)
    ex.add_argument("--limit-positions", type=int, default=4_000_000)
    ex.add_argument("--out", default="data/positions_v2_2025-01.parquet")
    ex.add_argument("--flush-every", type=int, default=500_000)
    ex.set_defaults(func=cmd_extract)

    rp = sub.add_parser("report", help="score the reproduction and write the report")
    rp.add_argument("--new", default="data/positions_v2_2025-01.parquet")
    rp.add_argument("--old", required=True, help="version 1 positions.parquet")
    rp.add_argument("--shipped", required=True, help="shipped winprob_fit.json")
    rp.add_argument("--out", default="data/v3_step1_report.json")
    rp.add_argument("--skip-old", action="store_true", help="skip the version 1 re-run")
    rp.set_defaults(func=cmd_report)

    dg = sub.add_parser("diagnose", help="explain a missed tolerance; adds to the report")
    dg.add_argument("--new", default="data/positions_v2_2025-01.parquet")
    dg.add_argument("--old", required=True, help="version 1 positions.parquet")
    dg.add_argument("--shipped", required=True, help="shipped winprob_fit.json")
    dg.add_argument("--report", default="data/v3_step1_report.json")
    dg.add_argument("--seeds", type=int, default=20)
    dg.set_defaults(func=cmd_diagnose)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
