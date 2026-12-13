"""Curve v4: how well do the Lichess-fitted curves score chess.com games?

Reads chess.com rows (`build_history_rows.py` over `score_chesscom.py` output) and
reports, for v2 (aligned refit), v3.4 and each given v4 model:

- log-loss, worst decile and Plan 001 regions;
- calibration residual by average-rating band and by time class.

Every judgement uses only the judging players' games (`player_split.json`, see
`collect_chesscom.py split`). Site-aware v4 models were fitted on the other
players' games, and so is the cheapest fix tested here, a rating map for
chess.com: both ratings become `a + b * rating` before scoring.

chess.com publishes post-game ratings, which carry the result. Pass `--pregame`
(`collect_chesscom.py pregame`) for honest numbers; without it every curve is
flattered.

Usage:
    uv run python research/scripts/chesscom_check.py --rows 'data/chesscom/rows/*.parquet' \
        --models data/v4_models/deploy.pkl --pregame data/chesscom/pregame.json \
        --out data/chesscom_report.json
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import pickle
import sys
from pathlib import Path

import numpy as np
import polars as pl
from scipy.optimize import minimize

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_history_rows import reference_logits  # noqa: E402
from fit_v3_gates import calibration_block, row_losses  # noqa: E402
from fit_v4 import chesscom_halves  # noqa: E402

RATING_BANDS = (0, 800, 1200, 1600, 2000, 10_000)
REPORT = Path("data/v34_report.json")


def _sigmoid(z: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-z))


def breakdown(frame: pl.DataFrame, p: np.ndarray) -> dict:
    y = frame["result"].to_numpy()
    avg = (frame["stm_rating"].to_numpy() + frame["opp_rating"].to_numpy()) / 2
    out: dict = {"bands": {}, "time_class": {}}
    for k in range(len(RATING_BANDS) - 1):
        lo, hi = RATING_BANDS[k], RATING_BANDS[k + 1]
        m = (avg >= lo) & (avg < hi)
        if m.sum():
            out["bands"][f"{lo}-{hi}"] = {
                "n": int(m.sum()),
                "residual_pp": float((p[m].mean() - y[m].mean()) * 100),
                "log_loss": float(row_losses(y[m], p[m]).mean()),
            }
    if "time_class" in frame.columns:
        for tc in sorted(frame["time_class"].unique().to_list()):
            m = (frame["time_class"] == tc).to_numpy()
            out["time_class"][tc] = {
                "n": int(m.sum()),
                "residual_pp": float((p[m].mean() - y[m].mean()) * 100),
                "log_loss": float(row_losses(y[m], p[m]).mean()),
            }
    return out


def judge(frame: pl.DataFrame, p: np.ndarray) -> dict:
    block = calibration_block(
        frame.rename({"eval_scalar": "eval_cp"}), frame["result"].to_numpy(), p
    )
    block.pop("deciles", None)
    block.update(breakdown(frame, p))
    return block


def with_ratings(frame: pl.DataFrame, a: float, b: float, report: dict) -> pl.DataFrame:
    """Map both ratings and recompute the reference logits that read them."""
    mapped = frame.with_columns(
        (a + b * pl.col("stm_rating")).alias("stm_rating"),
        (a + b * pl.col("opp_rating")).alias("opp_rating"),
    )
    v34, v2 = reference_logits(mapped, report)
    return mapped.with_columns(pl.Series("v34_logit", v34), pl.Series("v2_logit", v2))


def with_pregame(frame: pl.DataFrame, pregame: dict, mode: str, report: dict) -> pl.DataFrame:
    """Keep games whose pre-game ratings are known and set the ratings `mode` asks for.

    chess.com's published ratings are post-game (`collect_chesscom.py pregame`).
    `post` keeps them, on the same games, as the baseline. `exact` uses both
    players' pre-game ratings from their archives. `app` mimics the app, which
    sees only the reviewing player's archive: one player (by game hash) gets the
    exact rating, the other their post-game rating moved back by the first's change.
    """
    rows = []
    for site, entry in pregame.items():
        w, b, wp, bp = (entry.get(k) for k in ("white", "black", "white_post", "black_post"))
        if None in (w, b, wp, bp):
            continue
        if mode == "app":
            if hashlib.sha256(site.encode()).digest()[0] % 2 == 0:
                b = bp + (wp - w)
            else:
                w = wp + (bp - b)
        elif mode == "post":
            w, b = wp, bp
        rows.append((site, float(w), float(b)))
    ratings = pl.DataFrame(rows, schema=["site", "white_pre", "black_pre"], orient="row")
    white = pl.col("ply") % 2 == 0
    mapped = (
        frame.join(ratings, on="site", how="inner")
        .with_columns(
            pl.when(white)
            .then(pl.col("white_pre"))
            .otherwise(pl.col("black_pre"))
            .alias("stm_rating"),
            pl.when(white)
            .then(pl.col("black_pre"))
            .otherwise(pl.col("white_pre"))
            .alias("opp_rating"),
        )
        .drop("white_pre", "black_pre")
    )
    v34, v2 = reference_logits(mapped, report)
    return mapped.with_columns(pl.Series("v34_logit", v34), pl.Series("v2_logit", v2))


def predict(model_entry: dict, frame: pl.DataFrame) -> np.ndarray:
    x = frame.select(model_entry["features"]).to_numpy().astype(np.float64)
    return model_entry["model"].predict_proba(x)[:, 1]


def fit_rating_map(train: pl.DataFrame, scorer, report: dict) -> tuple[float, float]:
    """Fit `a + b * rating`. The offset is searched in hundreds of points so the
    simplex steps in both parameters are a sensible size from the start."""
    y = train["result"].to_numpy()

    def loss(params: np.ndarray) -> float:
        a, b = params[0] * 100.0, params[1]
        return float(row_losses(y, scorer(with_ratings(train, a, b, report))).mean())

    best = minimize(
        loss,
        x0=np.array([0.0, 1.0]),
        method="Nelder-Mead",
        options={
            "initial_simplex": [[0, 1], [3, 1], [0, 1.2]],
            "xatol": 0.01,
            "fatol": 1e-6,
            "maxiter": 150,
        },
    )
    return float(best.x[0] * 100.0), float(best.x[1])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rows", required=True)
    parser.add_argument("--models", nargs="*", type=Path, default=[])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--pregame", type=Path, default=None)
    parser.add_argument("--pregame-mode", choices=("post", "exact", "app"), default="exact")
    args = parser.parse_args()

    frame = pl.concat(
        [
            pl.read_parquet(p)
            for p in sorted(p for part in args.rows.split() for p in glob.glob(part))
        ],
        how="vertical_relaxed",
    )
    # Every row is from chess.com, with evals from Stockfish 16 at depth 12 as in the
    # app; models with either source flag read it.
    frame = frame.with_columns(
        pl.lit(1.0).cast(pl.Float32).alias("is_chesscom"),
        pl.lit(1.0).cast(pl.Float32).alias("eval_d12"),
    )
    report = json.loads(REPORT.read_text())
    if args.pregame is not None:
        pregame = json.loads(args.pregame.read_text())
        frame = with_pregame(frame, pregame, args.pregame_mode, report)
    models = {path.stem: pickle.load(path.open("rb")) for path in args.models}
    scorers = {
        "v2_aligned": lambda f: _sigmoid(f["v2_logit"].to_numpy()),
        "v34": lambda f: _sigmoid(f["v34_logit"].to_numpy()),
        **{f"v4_{name}": (lambda f, m=m: predict(m, f)) for name, m in models.items()},
    }
    halves = chesscom_halves(frame["site"])
    fit_half = frame.filter(pl.Series(halves == "fit"))
    test_half = frame.filter(pl.Series(halves == "test"))
    out: dict = {
        "rows": test_half.height,
        "games": test_half["site"].n_unique(),
        "fit_rows": fit_half.height,
        "fit_games": fit_half["site"].n_unique(),
        "all": {},
        "map": {},
    }
    for name, scorer in scorers.items():
        plain = judge(test_half, scorer(test_half))
        out["all"][name] = plain
        line = (
            f"{name}: log-loss {plain['log_loss']:.5f}, "
            f"worst decile {plain['worst_decile_pp']:.2f}pp"
        )
        if fit_half.height:
            a, b = fit_rating_map(fit_half, scorer, report)
            mapped = judge(test_half, scorer(with_ratings(test_half, a, b, report)))
            out["map"][name] = {"a": a, "b": b, "mapped": mapped}
            line += (
                f"; mapped (a={a:.1f}, b={b:.3f}) {mapped['log_loss']:.5f}, "
                f"worst decile {mapped['worst_decile_pp']:.2f}pp"
            )
        print(line, file=sys.stderr)
    args.out.write_text(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
