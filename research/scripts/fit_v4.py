"""Curve v4: gradient-boosted trees on history features, judged against v3.4.

Fits `HistGradientBoostingClassifier` on `rows_v4` training files and scores the
validation files beside v3.4 and the aligned v2 refit on the same rows.

The model is constrained non-decreasing in `ev_cp` and, when present, `v34_logit`.
Both constraints hold exactly in every tree, and `v34_logit` never falls as the eval
rises, so the fitted score never falls as the eval rises. `mate_sign` carries no
constraint, so scoring applies `trees.guard_mate`, as the app does: a mate never
scores below the non-mate eval at the clamp on its side.

Draws enter as two half-weight rows, one win and one loss, which makes the binary
cross-entropy equal to the expected-score cross-entropy the curves are judged on.
Early stopping uses a game-held-out slice of the training files, never validation.

Usage:
    uv run python research/scripts/fit_v4.py --train 'data/rows_v4/*_p05.parquet' \
        --valid 'data/rows_v4/*_p0375.parquet' --groups base base_v34 pace all \
        --out data/v4_report.json
"""

from __future__ import annotations

import argparse
import gc
import glob
import hashlib
import json
import pickle
import resource
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl
from sklearn.ensemble import HistGradientBoostingClassifier

from swindlefish.winprob.trees import guard_mate

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_history_rows import REPORT, mate_level_rows, validate_sources  # noqa: E402
from fit_v3_gates import (  # noqa: E402
    calibration_block,
    cluster_bootstrap_delta,
    g4_mask,
    region_residual_pp,
    row_losses,
)

BASE = (
    "ev_cp", "mate_sign", "mate_moves", "stm_rating", "opp_rating", "stm_clock",
    "opp_clock", "base_seconds", "increment",
)  # fmt: skip
PACE = (
    "ply", "stm_last_spent", "stm_recent_spent", "stm_mean_spent", "opp_last_spent",
    "opp_recent_spent", "stm_clock_drain",
)  # fmt: skip
EVAL_HISTORY = ("ev_lag1", "ev_lag2", "ev_lag4", "ev_lag8", "ev_max10", "ev_min10")
BOARD = (
    "stm_pawns", "stm_knights", "stm_bishops", "stm_rooks", "stm_queens", "opp_pawns",
    "opp_knights", "opp_bishops", "opp_rooks", "opp_queens", "stm_legal_moves",
    "opp_legal_moves", "in_check",
)  # fmt: skip
TITLES = ("stm_titled", "opp_titled")
DERIVED = (
    "ev_std10", "ev_max_drop10", "plies_since_capture", "stm_fast_moves5",
    "opp_fast_moves5", "clock_share",
)  # fmt: skip

GROUPS = {
    "base": BASE,
    "base_v34": (*BASE, "v34_logit"),
    "pace": (*BASE, "v34_logit", *PACE),
    "evalhist": (*BASE, "v34_logit", *EVAL_HISTORY),
    "board": (*BASE, "v34_logit", *BOARD),
    "all": (*BASE, "v34_logit", *PACE, *EVAL_HISTORY, *BOARD, *TITLES, *DERIVED),
    "all_no_v34": (*BASE, *PACE, *EVAL_HISTORY, *BOARD, *TITLES, *DERIVED),
    # What the app can supply today: it collapses mates to +/-10000 (no distance), and
    # chess.com PGNs carry no titles.
    "deploy": tuple(
        n for n in (*BASE, "v34_logit", *PACE, *EVAL_HISTORY, *BOARD, *DERIVED) if n != "mate_moves"
    ),
}
GROUPS["deploy_site"] = (*GROUPS["deploy"], "is_chesscom")
GROUPS["deploy_mate"] = (*GROUPS["deploy"], "mate_moves")
# Whether the evals come from the app's depth-12 search (`rescore_games.py`) rather
# than Lichess's deeper server analysis. The app always passes 1.
GROUPS["deploy_d12"] = (*GROUPS["deploy"], "eval_d12")
D12_SUFFIX = "+d12"
DERIVED_FLAGS = {"is_chesscom", "eval_d12"}
MONOTONE_UP = {"ev_cp", "v34_logit"}

EARLY_STOP_SHARE = 0.05
PARAMS = {
    "learning_rate": 0.08,
    "max_iter": 3000,
    "max_leaf_nodes": 63,
    "min_samples_leaf": 400,
    "l2_regularization": 1.0,
    "max_bins": 255,
    "early_stopping": True,
    "n_iter_no_change": 40,
    "tol": 1e-7,
    "scoring": "loss",
    "random_state": 0,
}


def load(pattern: str) -> pl.DataFrame:
    """Rows from every file matching any of the space-separated globs in `pattern`."""
    paths = sorted(p for part in pattern.split() for p in glob.glob(part))
    if not paths:
        raise SystemExit(f"no files match {pattern}")
    frame = pl.concat([pl.read_parquet(p) for p in paths], how="diagonal_relaxed")
    return _flags(frame)


def _flags(frame: pl.DataFrame) -> pl.DataFrame:
    """Derive the source flags from `month`: "chesscom", or a Lichess month + D12_SUFFIX."""
    validate_sources(frame)
    return frame.with_columns(
        (pl.col("month") == "chesscom").cast(pl.Float32).alias("is_chesscom"),
        pl.col("month").str.ends_with(D12_SUFFIX).cast(pl.Float32).alias("eval_d12"),
    )


def game_hash_share(sites: pl.Series) -> np.ndarray:
    """Stable per-game draw in [0, 1) for the early-stopping split."""
    return np.array(
        [int(hashlib.sha256(s.encode()).hexdigest()[:8], 16) / 2**32 for s in sites.to_list()]
    )


def soft_label_matrix(
    frame: pl.DataFrame,
    names: tuple[str, ...],
    mask: np.ndarray,
    chesscom_weight: float = 1.0,
    d12_weight: float = 1.0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Float64 design matrix for the rows in `mask`, draws split into two half-weight rows.

    Built column by column straight into float64, the dtype the estimator copies to
    anyway, so the largest array exists once.
    """
    y_all = frame["result"].to_numpy()
    rows = np.flatnonzero(mask)
    draw = y_all[rows] == 0.5
    order = np.concatenate([rows[~draw], rows[draw], rows[draw]])
    x = np.empty((order.size, len(names)), dtype=np.float64)
    for k, name in enumerate(names):
        x[:, k] = frame[name].to_numpy()[order]
    n_decisive, n_draw = int((~draw).sum()), int(draw.sum())
    y = np.concatenate([y_all[rows[~draw]], np.ones(n_draw), np.zeros(n_draw)]).astype(np.int8)
    w = np.concatenate([np.ones(n_decisive), np.full(2 * n_draw, 0.5)])
    for flag, weight in (("is_chesscom", chesscom_weight), ("eval_d12", d12_weight)):
        if weight != 1.0:
            w *= np.where(frame[flag].to_numpy()[order] == 1.0, weight, 1.0)
    return x, y, w


PLAYER_SPLIT = Path("data/chesscom/player_split.json")


def chesscom_halves(sites: pl.Series) -> np.ndarray:
    """Each chess.com game's half, by player: "fit", "test" or "cross".

    `collect_chesscom.py` hashes each username to a half. A game belongs to a half
    only when both players do; games across halves are used by neither side, so no
    player is seen in a fit and then judged.
    """
    split = json.loads(PLAYER_SPLIT.read_text())
    return np.array([split.get(s, "cross") for s in sites.to_list()])


def _prepare(frame: pl.DataFrame, half: str = "fit") -> pl.DataFrame:
    """Derive `is_chesscom` and keep only the requested chess.com player split."""
    frame = _flags(frame)
    chesscom = (frame["is_chesscom"] == 1.0).to_numpy()
    if not chesscom.any():
        return frame
    if (
        "pregame_ratings" not in frame.columns
        or not frame.filter(pl.Series(chesscom))["pregame_ratings"].fill_null(False).all()
    ):
        raise ValueError("Rebuild chess.com rows with pre-game ratings before fitting or scoring")
    keep = ~chesscom
    keep[chesscom] = chesscom_halves(frame["site"].filter(pl.Series(chesscom))) == half
    return frame.filter(pl.Series(keep))


def _read_split(path, names):
    columns = [*names, "result", "site", "month"]
    if "pregame_ratings" in pl.read_parquet_schema(path):
        columns.append("pregame_ratings")
    return _prepare(pl.read_parquet(path, columns=columns))


def streamed_matrices(
    pattern: str,
    names: tuple[str, ...],
    chesscom_weight: float = 1.0,
    d12_weight: float = 1.0,
) -> tuple:
    """`training_matrices` built file by file, so no whole training frame is ever held.

    Two passes: the first reads only `result` and `site` to size the arrays, the
    second fills them. Rows land in file order rather than `soft_label_matrix`'s
    decisive-then-draws order; the estimator does not depend on row order.
    """
    paths = sorted(p for part in pattern.split() for p in glob.glob(part))
    counts = {"t": 0, "v": 0}
    stored = [n for n in names if n not in DERIVED_FLAGS]
    for path in paths:
        meta = _read_split(path, [])
        stop = game_hash_share(meta["site"]) < EARLY_STOP_SHARE
        draws = meta["result"].to_numpy() == 0.5
        counts["t"] += int((~stop).sum() + (draws & ~stop).sum())
        counts["v"] += int(stop.sum() + (draws & stop).sum())
    arrays = {
        key: (
            np.empty((n, len(names)), dtype=np.float64),
            np.empty(n, dtype=np.int8),
            np.empty(n, dtype=np.float64),
        )
        for key, n in counts.items()
    }
    filled = {"t": 0, "v": 0}
    for path in paths:
        frame = _read_split(path, stored)
        stop = game_hash_share(frame["site"]) < EARLY_STOP_SHARE
        for key, mask in (("t", ~stop), ("v", stop)):
            x, y, w = soft_label_matrix(frame, names, mask, chesscom_weight, d12_weight)
            a = filled[key]
            arrays[key][0][a : a + len(y)] = x
            arrays[key][1][a : a + len(y)] = y
            arrays[key][2][a : a + len(y)] = w
            filled[key] += len(y)
        del frame
    assert filled == counts
    return (*arrays["t"], *arrays["v"])


def training_matrices(
    train: pl.DataFrame, names: tuple[str, ...], chesscom_weight=1.0, d12_weight=1.0
) -> tuple:
    stop = game_hash_share(train["site"]) < EARLY_STOP_SHARE
    return (
        *soft_label_matrix(train, names, ~stop, chesscom_weight, d12_weight),
        *soft_label_matrix(train, names, stop, chesscom_weight, d12_weight),
    )


def fit_matrices(
    matrices: tuple, names: tuple[str, ...], params: dict | None = None
) -> HistGradientBoostingClassifier:
    xt, yt, wt, xv, yv, wv = matrices
    model = HistGradientBoostingClassifier(
        **(params or PARAMS), monotonic_cst=[1 if n in MONOTONE_UP else 0 for n in names]
    )
    model.fit(xt, yt, sample_weight=wt, X_val=xv, y_val=yv, sample_weight_val=wv)
    return model


def judge(valid: pl.DataFrame, p: np.ndarray, ref: np.ndarray) -> dict:
    y = valid["result"].to_numpy()
    frame = valid.rename({"eval_scalar": "eval_cp"})
    block = calibration_block(frame, y, p)
    delta = cluster_bootstrap_delta(valid["site"].to_numpy(), row_losses(y, p), row_losses(y, ref))
    g4 = g4_mask(valid["increment"].to_numpy(), valid["stm_clock"].to_numpy())
    block["delta_vs_v34"] = {"point": delta[0], "ci95": [delta[1], delta[2]]}
    block["g4"] = dict(zip(("n", "residual_pp"), region_residual_pp(y, p, g4), strict=True))
    block.pop("deciles", None)
    return block


def predict_v4(
    model: HistGradientBoostingClassifier,
    frame: pl.DataFrame,
    names: tuple[str, ...],
    report: dict,
) -> np.ndarray:
    """Scores for every row, with the mate guard the app applies (`trees.guard_mate`)."""
    p = model.predict_proba(frame.select(names).to_numpy().astype(np.float64))[:, 1]
    mate = (frame["is_mate"] == 1).to_numpy()
    if "mate_sign" not in names or not mate.any():
        return p
    level = mate_level_rows(frame.filter(pl.Series(mate)), report)
    p_level = model.predict_proba(level.select(names).to_numpy().astype(np.float64))[:, 1]
    p[mate] = guard_mate(p[mate], p_level, np.sign(frame["eval_scalar"].to_numpy()[mate]))
    return p


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-z))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--train", default="")
    parser.add_argument("--valid", required=True)
    parser.add_argument("--groups", nargs="+", default=["base", "base_v34", "all"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, default=Path("data/v4_models"))
    parser.add_argument("--params", default="{}", help="JSON overrides of PARAMS")
    parser.add_argument("--tag", default="", help="suffix for model files and report keys")
    parser.add_argument(
        "--stream", action="store_true", help="build one group's matrices file by file"
    )
    parser.add_argument("--chesscom-weight", type=float, default=1.0)
    parser.add_argument("--d12-weight", type=float, default=1.0)
    parser.add_argument(
        "--evaluate", nargs="+", type=Path, default=None, help="score saved models only"
    )
    args = parser.parse_args()

    params = {**PARAMS, **json.loads(args.params)}
    started = time.monotonic()
    args.model_dir.mkdir(parents=True, exist_ok=True)

    fitted: dict[str, tuple] = {}
    if args.evaluate:
        # Score saved models only; nothing is fitted. For the one-shot test set.
        train, train_rows = None, 0
        for path in args.evaluate:
            entry = pickle.load(path.open("rb"))
            GROUPS[path.stem] = tuple(entry["features"])
            fitted[path.stem] = (entry["model"], time.monotonic())
        args.groups = [path.stem for path in args.evaluate]
    elif args.stream:
        # Fit before the validation frame exists, so the two never share memory.
        if len(args.groups) != 1:
            raise SystemExit("--stream fits exactly one group")
        group = args.groups[0]
        t0 = time.monotonic()
        streamed = streamed_matrices(
            args.train, GROUPS[group], args.chesscom_weight, args.d12_weight
        )
        train_rows = int(streamed[1].size)
        print(f"train {train_rows:,} rows (soft-labelled)", file=sys.stderr)
        fitted[group] = (fit_matrices(streamed, GROUPS[group], params), t0)
        del streamed
        gc.collect()
        train = None
    else:
        train = _prepare(load(args.train))
        train_rows = train.height

    valid = _prepare(load(args.valid), "test")
    v34_report = json.loads(REPORT.read_text())
    print(f"train {train_rows:,} rows, valid {valid.height:,} rows", file=sys.stderr)
    p34 = _sigmoid(valid["v34_logit"].to_numpy())
    p2 = _sigmoid(valid["v2_logit"].to_numpy())
    report: dict = {
        "train": args.train,
        "valid": args.valid,
        "train_rows": train_rows,
        "valid_rows": valid.height,
        "valid_games": valid["site"].n_unique(),
        "params": params,
        "v34": judge(valid, p34, p34),
        "v2_aligned": judge(valid, p2, p34),
        "groups": {},
    }
    print(f"v3.4 valid log-loss {report['v34']['log_loss']:.5f}", file=sys.stderr)
    for index, group in enumerate(args.groups):
        names = GROUPS[group]
        if group in fitted:
            model, t0 = fitted.pop(group)
        else:
            t0 = time.monotonic()
            matrices = training_matrices(train, names, args.chesscom_weight, args.d12_weight)
            if index == len(args.groups) - 1:
                # The frame is not needed past the last group's matrices; dropping
                # it before the fit frees about a quarter of the peak.
                del train
                gc.collect()
            model = fit_matrices(matrices, names, params)
            del matrices
        p = predict_v4(model, valid, names, v34_report)
        result = judge(valid, p, p34)
        result["features"] = list(names)
        result["iterations"] = int(model.n_iter_)
        result["seconds"] = round(time.monotonic() - t0, 1)
        key = f"{group}{args.tag}"
        report["groups"][key] = result
        if not args.evaluate:
            with (args.model_dir / f"{key}.pkl").open("wb") as handle:
                pickle.dump({"model": model, "features": names}, handle)
        d = result["delta_vs_v34"]
        print(
            f"{key}: log-loss {result['log_loss']:.5f}, vs v3.4 {d['point']:+.5f} "
            f"[{d['ci95'][0]:+.5f}, {d['ci95'][1]:+.5f}], worst decile "
            f"{result['worst_decile_pp']:.2f}pp, {result['iterations']} trees, "
            f"{result['seconds']:.0f}s",
            file=sys.stderr,
        )
        args.out.write_text(json.dumps(report, indent=1))
    report["seconds"] = time.monotonic() - started
    report["peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    args.out.write_text(json.dumps(report, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
