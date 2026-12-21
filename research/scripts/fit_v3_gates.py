"""Plan 001 gates G0 to G5: the aligned baseline against v3 core.

Reads the per-month v3 files for the twelve training months, fits the aligned
baseline (ADR 018's fourteen features, `fit_monotone`) and v3 core (`feature_set="v3"`,
`fit_monotone`) on `split_by_game(game_id, 0.2, seed=0)`, and scores every gate the
plan fixes:

- G0: baseline worst decile <= 3pp, ADR 018 regional bars, monotone.
- G1: v3 core beats the baseline by >= 0.003 held-out log-loss, with a game-clustered
  bootstrap 95% CI (1,000 resamples, seed 1) excluding 0.
- G2: v3 core worst decile <= 3pp.
- G3: v3 core ADR 018 regional bars.
- G4: v3 core |residual| <= 5pp where increment >= 2 and the mover has < 15s.
- G5: v3 core monotone on the v2 grid and the v3 time-control grid.

Absolute log-loss is also reported with its standard deviation over split seeds 0 to
19, refitting both models per seed (ADR 022's reproduction section). The off-corpus
month is never read here.

Usage:
    uv run python research/scripts/fit_v3_gates.py --data-dir data
"""

from __future__ import annotations

import argparse
import gc
import json
import resource
import sys
import time
from pathlib import Path

import numpy as np
import polars as pl

from swindlefish.winprob.baselines import LichessFormula, StockfishWDL
from swindlefish.winprob.fit import (
    build_features,
    dense_constraint_rows,
    eval_columns,
    feature_names,
    fit_monotone,
    log_loss,
    max_calibration_error,
    monotone_constraint_rows,
    predict,
    predict_guarded,
    reliability,
    split_by_game,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from regional_calibration import regional_report, regions  # noqa: E402

TRAINING_MONTHS = (
    "2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04",
    "2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10",
)  # fmt: skip
OFF_CORPUS_MONTH = "2026-11"

# Plan 001 gates, fixed 2026-12-11 before any v3 measurement.
WORST_DECILE_BAR_PP = 3.0
REGION_BARS_PP = {
    "winning_scramble": 5.0,
    "mate_against": 2.0,
    "mate_for": 2.0,
    "unsaturated": 0.5,
    "saturated_non_mate": 1.0,
}
G1_MIN_GAIN = 0.003
G4_MIN_INCREMENT = 2
G4_MAX_CLOCK_S = 15.0
G4_BAR_PP = 5.0
BOOTSTRAP_RESAMPLES = 1000
BOOTSTRAP_SEED = 1
SPREAD_SEEDS = tuple(range(20))
MAX_RSS_BYTES = 6 * 1024**3

COLUMNS = (
    "game_id", "eval_cp", "is_mate", "stm_rating", "opp_rating", "stm_clock",
    "opp_clock", "base_seconds", "increment", "result",
)  # fmt: skip


class ResourceLimitExceeded(RuntimeError):
    """Peak resident memory crossed the plan's analysis limit."""


def _peak_rss_bytes() -> int:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return int(peak if sys.platform == "darwin" else peak * 1024)


def check_memory(limit: int | None = None) -> int:
    peak = _peak_rss_bytes()
    if peak > (MAX_RSS_BYTES if limit is None else limit):
        raise ResourceLimitExceeded(f"peak resident memory {peak / 1024**3:.2f} GB")
    return peak


def load_months(
    data_dir: Path,
    months: tuple[str, ...] = TRAINING_MONTHS,
    prefix: str = "positions_v3_",
) -> pl.DataFrame:
    """Concatenate the training months, model columns only. Refuses the sealed month."""
    if OFF_CORPUS_MONTH in months:
        raise ValueError(f"{OFF_CORPUS_MONTH} is sealed until G8 and G9")
    frames = []
    for month in months:
        path = data_dir / f"{prefix}{month}.parquet"
        frame = pl.read_parquet(path, columns=list(COLUMNS))
        versions = pl.read_parquet(path, columns=["schema_version"])["schema_version"].unique()
        if versions.to_list() != [2]:
            raise ValueError(f"{path} has schema_version {versions.to_list()}, expected [2]")
        frames.append(frame)
    return pl.concat(frames)


def design(frame: pl.DataFrame, feature_set: str) -> np.ndarray:
    def col(name: str) -> np.ndarray:
        return frame[name].to_numpy().astype(np.float64)

    extra = (
        {"base_seconds": col("base_seconds"), "increment": col("increment")}
        if feature_set != "v2"
        else {}
    )
    return build_features(
        col("eval_cp"),
        col("stm_rating"),
        col("opp_rating"),
        col("stm_clock"),
        col("opp_clock"),
        frame["is_mate"].cast(pl.Boolean).to_numpy(),
        feature_set=feature_set,
        **extra,
    )


def row_losses(y: np.ndarray, p: np.ndarray) -> np.ndarray:
    """Per-row binary cross-entropy, matching `log_loss` when averaged."""
    q = np.clip(p, 1e-12, 1.0 - 1e-12)
    return -(y * np.log(q) + (1.0 - y) * np.log(1.0 - q))


def cluster_bootstrap_delta(
    game_id: np.ndarray,
    loss_new: np.ndarray,
    loss_base: np.ndarray,
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> tuple[float, float, float]:
    """Mean `loss_new - loss_base` and its 95% CI, resampling whole games.

    Each resample draws games with replacement and takes the ratio of summed
    differences to summed row counts, so long and short games weigh by their rows.
    """
    _, inverse = np.unique(game_id, return_inverse=True)
    n_games = int(inverse.max()) + 1
    diff_by_game = np.bincount(inverse, weights=loss_new - loss_base, minlength=n_games)
    rows_by_game = np.bincount(inverse, minlength=n_games).astype(np.float64)
    point = float(diff_by_game.sum() / rows_by_game.sum())
    rng = np.random.default_rng(seed)
    estimates = np.empty(resamples)
    for i in range(resamples):
        weights = np.bincount(rng.integers(0, n_games, n_games), minlength=n_games)
        estimates[i] = (weights @ diff_by_game) / (weights @ rows_by_game)
    low, high = np.quantile(estimates, [0.025, 0.975])
    return point, float(low), float(high)


def g4_mask(increment: np.ndarray, stm_clock: np.ndarray) -> np.ndarray:
    """Plan 001's new region: increment >= 2s and the mover below 15s."""
    return (increment >= G4_MIN_INCREMENT) & (stm_clock < G4_MAX_CLOCK_S)


def region_residual_pp(y: np.ndarray, p: np.ndarray, mask: np.ndarray) -> tuple[int, float]:
    """Row count and predicted-minus-actual in percentage points within `mask`."""
    n = int(mask.sum())
    if n == 0:
        return 0, float("nan")
    return n, float((p[mask].mean() - y[mask].mean()) * 100.0)


def is_monotone(coefficients: np.ndarray, feature_set: str) -> dict:
    """Every grid step non-decreasing: `D @ w >= 0` on the plan's 50cp grid.

    Non-negative 50cp steps imply non-negative 100cp steps on the same grid, so this
    also covers the acceptance grid in `fit_winprob.py`. v3 is checked on the v2
    rating x clock grid at every time-control pair of the v3 grid.
    """
    slopes = monotone_constraint_rows(feature_set) @ coefficients
    return {
        "rows": int(slopes.size),
        "min_step": float(slopes.min()),
        "pass": bool((slopes >= 0).all()),
    }


def calibration_block(frame_test: pl.DataFrame, y: np.ndarray, p: np.ndarray) -> dict:
    curve = reliability(y, p)
    regions = {
        s.name: {"n": s.n, "residual_pp": s.residual_pp} for s in regional_report(frame_test, p)
    }
    bars = {
        name: {
            "residual_pp": regions[name]["residual_pp"],
            "bar_pp": bar,
            "pass": abs(regions[name]["residual_pp"]) <= bar,
        }
        for name, bar in REGION_BARS_PP.items()
        if name in regions
    }
    worst = max_calibration_error(curve)
    return {
        "log_loss": log_loss(y, p),
        "worst_decile_pp": worst,
        "worst_decile_pass": worst <= WORST_DECILE_BAR_PP,
        "deciles": [{"pred": a, "obs": b, "n": n} for a, b, n in curve],
        "regions": regions,
        "region_bars": bars,
        "regions_pass": all(b["pass"] for b in bars.values()) and len(bars) == len(REGION_BARS_PP),
    }


def fit_pair(
    x_base: np.ndarray, x_core: np.ndarray, y: np.ndarray, train: np.ndarray
) -> dict[str, tuple[np.ndarray, float, float]]:
    out = {}
    for name, x, feature_set in (("baseline", x_base, "v2"), ("core", x_core, "v3")):
        started = time.monotonic()
        x_train = x[train]
        coefficients, intercept = fit_monotone(x_train, y[train], feature_set=feature_set)
        del x_train
        gc.collect()
        out[name] = (coefficients, intercept, time.monotonic() - started)
        check_memory()
    return out


def run(data_dir: Path, *, spread_seeds: tuple[int, ...] = SPREAD_SEEDS) -> dict:
    started = time.monotonic()
    frame = load_months(data_dir)
    y = frame["result"].to_numpy().astype(np.float64)
    game_id = frame["game_id"].to_numpy()
    x_base = design(frame, "v2")
    x_core = design(frame, "v3")
    check_memory()
    print(f"loaded {frame.height:,} rows, {np.unique(game_id).size:,} games", file=sys.stderr)

    train, test = split_by_game(game_id, 0.2, 0)
    fits = fit_pair(x_base, x_core, y, train)
    p_base = predict(x_base, *fits["baseline"][:2])
    p_core = predict(x_core, *fits["core"][:2])
    frame_test = frame.filter(pl.Series(test))

    base_block = calibration_block(frame_test, y[test], p_base[test])
    core_block = calibration_block(frame_test, y[test], p_core[test])

    point, low, high = cluster_bootstrap_delta(
        game_id[test], row_losses(y[test], p_core[test]), row_losses(y[test], p_base[test])
    )
    increment = frame["increment"].to_numpy()
    stm_clock = frame["stm_clock"].to_numpy()
    region4 = g4_mask(increment[test], stm_clock[test])
    g4_n, g4_core = region_residual_pp(y[test], p_core[test], region4)
    _, g4_base = region_residual_pp(y[test], p_base[test], region4)

    mono_base = is_monotone(fits["baseline"][0], "v2")
    mono_core = is_monotone(fits["core"][0], "v3")

    gates = {
        "G0": {
            "worst_decile_pp": base_block["worst_decile_pp"],
            "regions_pass": base_block["regions_pass"],
            "monotone": mono_base["pass"],
            "pass": (
                base_block["worst_decile_pass"] and base_block["regions_pass"] and mono_base["pass"]
            ),
        },
        "G1": {
            "delta": point,
            "ci95": [low, high],
            "gain": -point,
            "bar": G1_MIN_GAIN,
            "pass": -point >= G1_MIN_GAIN and high < 0,
        },
        "G2": {
            "worst_decile_pp": core_block["worst_decile_pp"],
            "bar_pp": WORST_DECILE_BAR_PP,
            "pass": core_block["worst_decile_pass"],
        },
        "G3": {"region_bars": core_block["region_bars"], "pass": core_block["regions_pass"]},
        "G4": {
            "n": g4_n,
            "residual_pp": g4_core,
            "baseline_residual_pp": g4_base,
            "bar_pp": G4_BAR_PP,
            "pass": g4_n > 0 and abs(g4_core) <= G4_BAR_PP,
        },
        "G5": {"v3_grid": mono_core, "pass": mono_core["pass"]},
    }

    report = {
        "rows": frame.height,
        "games": int(np.unique(game_id).size),
        "train_rows": int(train.sum()),
        "test_rows": int(test.sum()),
        "test_games": int(np.unique(game_id[test]).size),
        "rows_by_month": {
            m: int(((game_id // 1_000_000) == _month_index(m)).sum()) for m in TRAINING_MONTHS
        },
        "baseline": {
            **base_block,
            "coefficients": fits["baseline"][0].tolist(),
            "intercept": fits["baseline"][1],
            "fit_seconds": fits["baseline"][2],
            "monotone": mono_base,
        },
        "core": {
            **core_block,
            "coefficients": fits["core"][0].tolist(),
            "intercept": fits["core"][1],
            "fit_seconds": fits["core"][2],
            "monotone": mono_core,
        },
        "gates": gates,
        "core_ships": all(gates[g]["pass"] for g in ("G1", "G2", "G3", "G4", "G5")),
    }
    _write_fits(data_dir, report, train, test, game_id)
    print(json.dumps(gates, indent=2), file=sys.stderr)

    spread = {"baseline": [], "core": []}
    for seed in spread_seeds:
        tr, te = split_by_game(game_id, 0.2, seed)
        seed_fits = fit_pair(x_base, x_core, y, tr)
        spread["baseline"].append(log_loss(y[te], predict(x_base[te], *seed_fits["baseline"][:2])))
        spread["core"].append(log_loss(y[te], predict(x_core[te], *seed_fits["core"][:2])))
        print(
            f"  seed {seed}: baseline {spread['baseline'][-1]:.5f}, core {spread['core'][-1]:.5f}",
            file=sys.stderr,
        )
    report["seed_spread"] = {
        name: {
            "seeds": list(spread_seeds),
            "log_loss": values,
            "mean": float(np.mean(values)),
            "sd": float(np.std(values, ddof=1)) if len(values) > 1 else float("nan"),
        }
        for name, values in spread.items()
    }
    report["peak_rss_bytes"] = check_memory()
    report["seconds"] = time.monotonic() - started
    return report


def _month_index(month: str) -> int:
    year, _, number = month.partition("-")
    return (int(year) - 2000) * 12 + int(number)


def _write_fits(
    data_dir: Path, report: dict, train: np.ndarray, test: np.ndarray, game_id: np.ndarray
) -> None:
    for name, feature_set, out in (
        ("baseline", "v2", "v3_fit_baseline.json"),
        ("core", "v3", "v3_fit_core.json"),
    ):
        block = report[name]
        payload = {
            "coefficients": block["coefficients"],
            "intercept": block["intercept"],
            "feature_names": list(feature_names(feature_set)),
            "feature_set": feature_set,
            "n_train": int(train.sum()),
            "n_test": int(test.sum()),
            "n_train_games": int(np.unique(game_id[train]).size),
            "n_test_games": int(np.unique(game_id[test]).size),
            "test_log_loss": block["log_loss"],
            "months": list(TRAINING_MONTHS),
        }
        (data_dir / out).write_text(json.dumps(payload, indent=2))


# --- Plan 001 v3.1 ---------------------------------------------------------------

V31_CANDIDATES = ("v3_flag", "v3_flag_inc")
FRESH_PREFIX = "positions_v3fresh_"
# v3.2, pre-registered 2026-12-12: the months whose Lichess evals match the app's
# Stockfish 16 scale, and the phase 0.75 gate windows of those months.
V32_MONTHS = TRAINING_MONTHS[:9]
P75_PREFIX = "positions_v3p75_"


def choose_candidate(losses: dict[str, float]) -> str:
    """The pre-registered rule: lower seed-0 held-out log-loss; ties go to C1."""
    first, second = V31_CANDIDATES
    return second if losses[second] < losses[first] else first


def run_selection(data_dir: Path) -> dict:
    """Fit C1 and C2 on the seed-0 training split of data already seen."""
    frame = load_months(data_dir)
    train, test = split_by_game(frame["game_id"].to_numpy(), 0.2, 0)
    # Separate frames per split, so no full design matrix is copied by a mask.
    train_frame = frame.filter(pl.Series(train))
    test_frame = frame.filter(pl.Series(test))
    del frame
    y_train = train_frame["result"].to_numpy().astype(np.float64)
    y_test = test_frame["result"].to_numpy().astype(np.float64)
    losses = {}
    for feature_set in V31_CANDIDATES:
        x = design(train_frame, feature_set)
        coefficients, intercept = fit_monotone(x, y_train, feature_set=feature_set)
        del x
        gc.collect()
        x_test = design(test_frame, feature_set)
        losses[feature_set] = log_loss(y_test, predict(x_test, coefficients, intercept))
        del x_test
        gc.collect()
        check_memory()
        print(f"  {feature_set}: seed-0 held-out {losses[feature_set]:.6f}", file=sys.stderr)
    return {"seed0_test_log_loss": losses, "chosen": choose_candidate(losses)}


def run_fresh(data_dir: Path, chosen: str) -> dict:
    """Fit on all twelve training months; score the baseline and `chosen` on fresh games."""
    report = judge(data_dir, chosen, TRAINING_MONTHS, FRESH_PREFIX)
    report["baseline_eligible"] = True
    return report


def run_v32(data_dir: Path) -> dict:
    """v3.2: fit on the nine pre-change months; gates G0 to G5 on their phase 0.75 windows.

    G0 is the fallback rule here, not a record: the baseline ships if C2 fails and
    the baseline passes G0 and the December G8 and G9.
    """
    report = judge(data_dir, "v3_flag_inc", V32_MONTHS, P75_PREFIX)
    report["gates"]["G0"] = report["gates"].pop("baseline_G0_record_only")
    report["baseline_eligible"] = report["gates"]["G0"]["pass"]
    return report


def judge(data_dir: Path, chosen: str, months: tuple[str, ...], judge_prefix: str) -> dict:
    """Fit the baseline and `chosen` on `months` (phase 0.5); score them on `judge_prefix`."""
    started = time.monotonic()
    train_frame = load_months(data_dir, months)
    y_train = train_frame["result"].to_numpy().astype(np.float64)
    fits = {}
    for name, feature_set in (("baseline", "v2"), ("candidate", chosen)):
        x = design(train_frame, feature_set)
        fits[name] = fit_monotone(x, y_train, feature_set=feature_set)
        del x
        gc.collect()
        check_memory()
    train_rows = train_frame.height
    del train_frame, y_train
    gc.collect()

    fresh = load_months(data_dir, months, prefix=judge_prefix)
    y = fresh["result"].to_numpy().astype(np.float64)
    game_id = fresh["game_id"].to_numpy()
    p = {}
    for name, feature_set in (("baseline", "v2"), ("candidate", chosen)):
        p[name] = predict(design(fresh, feature_set), *fits[name])
    blocks = {name: calibration_block(fresh, y, p[name]) for name in p}
    point, low, high = cluster_bootstrap_delta(
        game_id, row_losses(y, p["candidate"]), row_losses(y, p["baseline"])
    )
    _, low_c, high_c = cluster_bootstrap_delta(
        game_id, row_losses(y, p["candidate"]), np.zeros_like(y)
    )
    region4 = g4_mask(fresh["increment"].to_numpy(), fresh["stm_clock"].to_numpy())
    g4_n, g4_candidate = region_residual_pp(y, p["candidate"], region4)
    _, g4_baseline = region_residual_pp(y, p["baseline"], region4)
    mono_candidate = is_monotone(fits["candidate"][0], chosen)
    mono_baseline = is_monotone(fits["baseline"][0], "v2")

    gates = {
        "G1": {
            "delta": point, "ci95": [low, high], "gain": -point, "bar": G1_MIN_GAIN,
            "pass": -point >= G1_MIN_GAIN and high < 0,
        },
        "G2": {
            "worst_decile_pp": blocks["candidate"]["worst_decile_pp"],
            "bar_pp": WORST_DECILE_BAR_PP,
            "pass": blocks["candidate"]["worst_decile_pass"],
        },
        "G3": {
            "region_bars": blocks["candidate"]["region_bars"],
            "pass": blocks["candidate"]["regions_pass"],
        },
        "G4": {
            "n": g4_n, "residual_pp": g4_candidate, "baseline_residual_pp": g4_baseline,
            "bar_pp": G4_BAR_PP, "pass": g4_n > 0 and abs(g4_candidate) <= G4_BAR_PP,
        },
        "G5": {"grid": mono_candidate, "pass": mono_candidate["pass"]},
        "baseline_G0_record_only": {
            "worst_decile_pp": blocks["baseline"]["worst_decile_pp"],
            "region_bars": blocks["baseline"]["region_bars"],
            "monotone": mono_baseline["pass"],
            "pass": (
                blocks["baseline"]["worst_decile_pass"]
                and blocks["baseline"]["regions_pass"]
                and mono_baseline["pass"]
            ),
        },
    }  # fmt: skip
    return {
        "chosen": chosen,
        "months": list(months),
        "judge_prefix": judge_prefix,
        "train_rows": train_rows,
        "fresh_rows": fresh.height,
        "fresh_games": int(np.unique(game_id).size),
        "baseline": {
            **blocks["baseline"],
            "coefficients": fits["baseline"][0].tolist(),
            "intercept": fits["baseline"][1],
        },
        "candidate": {
            **blocks["candidate"],
            "log_loss_ci95": [low_c, high_c],
            "coefficients": fits["candidate"][0].tolist(),
            "intercept": fits["candidate"][1],
            "feature_names": list(feature_names(chosen)),
        },
        "gates": gates,
        "candidate_ships": all(gates[g]["pass"] for g in ("G1", "G2", "G3", "G4", "G5")),
        "peak_rss_bytes": check_memory(),
        "seconds": time.monotonic() - started,
    }


# v3.3, pre-registered 2026-12-12 after v3.2 missed G3 by 0.04pp.
V33_CANDIDATES = ("v3_flag_inc_r", "v3_flag_inc_m", "v3_flag_inc_rm")
P875_PREFIX = "positions_v3p875_"
V33_TIE_PP = 0.05


def choose_v33(results: dict[str, dict], c2_log_loss: float) -> str | None:
    """The plan's rule: eligible if monotone, |winning_scramble| <= 5pp held out (the
    G3 bar) and held-out log-loss no worse than C2; pick the smallest absolute residual,
    a tie within 0.05pp going to fewer features. None if nothing is eligible."""
    bar = REGION_BARS_PP["winning_scramble"]
    eligible = [
        (abs(r["winning_scramble_pp"]), r["n_features"], name)
        for name, r in results.items()
        if r["monotone"] and abs(r["winning_scramble_pp"]) <= bar and r["log_loss"] <= c2_log_loss
    ]
    if not eligible:
        return None
    best = min(e[0] for e in eligible)
    tied = [e for e in eligible if e[0] - best <= V33_TIE_PP]
    return min(tied, key=lambda e: (e[1], e[0]))[2]


def run_v33_selection(data_dir: Path) -> dict:
    """Fit C2 and E1 to E3 on the seed-0 split of the nine phase 0.5 months; pick one."""
    started = time.monotonic()
    frame = load_months(data_dir, V32_MONTHS)
    train, test = split_by_game(frame["game_id"].to_numpy(), 0.2, seed=0)
    # Separate frames so no full-size design matrix and its row slices coexist.
    train_frame = frame.filter(pl.Series(train))
    test_frame = frame.filter(pl.Series(test))
    del frame
    gc.collect()
    y_train = train_frame["result"].to_numpy().astype(np.float64)
    y_test = test_frame["result"].to_numpy().astype(np.float64)
    mask = regions(test_frame)["winning_scramble"].to_numpy()
    results = {}
    for feature_set in ("v3_flag_inc", *V33_CANDIDATES):
        x_train = design(train_frame, feature_set)
        coefficients, intercept = fit_monotone(x_train, y_train, feature_set=feature_set)
        del x_train
        gc.collect()
        p = predict(design(test_frame, feature_set), coefficients, intercept)
        _, ws = region_residual_pp(y_test, p, mask)
        results[feature_set] = {
            "log_loss": log_loss(y_test, p),
            "winning_scramble_pp": ws,
            "worst_decile_pp": max_calibration_error(reliability(y_test, p)),
            "monotone": is_monotone(coefficients, feature_set)["pass"],
            "min_step": is_monotone(coefficients, feature_set)["min_step"],
            "n_features": len(feature_names(feature_set)),
            "coefficients": coefficients.tolist(),
            "intercept": intercept,
        }
        check_memory()
    c2 = results["v3_flag_inc"]
    chosen = choose_v33({k: results[k] for k in V33_CANDIDATES}, c2["log_loss"])
    return {
        "split": {"test_fraction": 0.2, "seed": 0, "test_rows": int(test.sum())},
        "winning_scramble_rows": int(mask.sum()),
        "results": results,
        "chosen": chosen,
        "peak_rss_bytes": check_memory(),
        "seconds": time.monotonic() - started,
    }


def run_v33(data_dir: Path, chosen: str) -> dict:
    """v3.3 gates: fit on the nine phase 0.5 months; G0 to G5 on phase 0.875 windows."""
    if chosen not in V33_CANDIDATES:
        raise ValueError(f"{chosen!r} is not a v3.3 candidate")
    report = judge(data_dir, chosen, V32_MONTHS, P875_PREFIX)
    report["gates"]["G0"] = report["gates"].pop("baseline_G0_record_only")
    report["baseline_eligible"] = report["gates"]["G0"]["pass"]
    return report


# v3.4, pre-registered 2026-12-12: E1 on the dense grid, every prediction guaranteed.
P375_PREFIX = "positions_v3p375_"
G5A_MAX_SHARE = 0.0001  # the guarantee may be active on at most 0.01% of gate rows
V34_CANDIDATE = "v3_flag_inc_r"


def guard_share(frame: pl.DataFrame, coefficients: np.ndarray, feature_set: str) -> float:
    """Measure the slope at +100 cp so a zero evaluation cannot mask a negative slope."""
    features = design(frame.with_columns(eval_cp=pl.lit(100)), feature_set)
    mask = eval_columns(feature_set)
    eval_part = features[:, mask] @ np.asarray(coefficients)[mask]
    return float(np.mean(eval_part < 0.0))


def run_v34(data_dir: Path) -> dict:
    """v3.4: dense-grid fits on the nine phase 0.5 months; gates on phase 0.375, guaranteed."""
    started = time.monotonic()
    models = {"baseline": "v2", "candidate": V34_CANDIDATE}
    train_frame = load_months(data_dir, V32_MONTHS)
    y_train = train_frame["result"].to_numpy().astype(np.float64)
    fits, grids = {}, {}
    for name, feature_set in models.items():
        grids[name] = dense_constraint_rows(feature_set)
        x = design(train_frame, feature_set)
        fits[name] = fit_monotone(x, y_train, feature_set=feature_set, constraint_rows=grids[name])
        del x
        gc.collect()
        check_memory()
    train_rows = train_frame.height
    del train_frame, y_train
    gc.collect()

    frame = load_months(data_dir, V32_MONTHS, prefix=P375_PREFIX)
    y = frame["result"].to_numpy().astype(np.float64)
    game_id = frame["game_id"].to_numpy()
    p, share, negative = {}, {}, {}
    for name, feature_set in models.items():
        x = design(frame, feature_set)
        p[name] = predict_guarded(x, *fits[name], feature_set)
        del x
        share[name] = guard_share(frame, fits[name][0], feature_set)
        negative[name] = int(round(share[name] * frame.height))
        gc.collect()
    blocks = {name: calibration_block(frame, y, p[name]) for name in models}
    point, low, high = cluster_bootstrap_delta(
        game_id, row_losses(y, p["candidate"]), row_losses(y, p["baseline"])
    )
    _, low_c, high_c = cluster_bootstrap_delta(
        game_id, row_losses(y, p["candidate"]), np.zeros_like(y)
    )
    region4 = g4_mask(frame["increment"].to_numpy(), frame["stm_clock"].to_numpy())
    g4_n, g4_candidate = region_residual_pp(y, p["candidate"], region4)
    _, g4_baseline = region_residual_pp(y, p["baseline"], region4)

    def g5(name: str) -> dict:
        return {
            "guard_share": share[name],
            "bar": G5A_MAX_SHARE,
            "pass": share[name] <= G5A_MAX_SHARE,
            "G5b_negative_slope_rows": negative[name],
            "G5b_dense_min_step": float((grids[name] @ fits[name][0]).min()),
        }

    gates = {
        "G0": {
            "worst_decile_pp": blocks["baseline"]["worst_decile_pp"],
            "region_bars": blocks["baseline"]["region_bars"],
            "G5a": g5("baseline"),
            "pass": (
                blocks["baseline"]["worst_decile_pass"]
                and blocks["baseline"]["regions_pass"]
                and g5("baseline")["pass"]
            ),
        },
        "G1": {
            "delta": point, "ci95": [low, high], "gain": -point, "bar": G1_MIN_GAIN,
            "pass": -point >= G1_MIN_GAIN and high < 0,
        },
        "G2": {
            "worst_decile_pp": blocks["candidate"]["worst_decile_pp"],
            "bar_pp": WORST_DECILE_BAR_PP,
            "pass": blocks["candidate"]["worst_decile_pass"],
        },
        "G3": {
            "region_bars": blocks["candidate"]["region_bars"],
            "pass": blocks["candidate"]["regions_pass"],
        },
        "G4": {
            "n": g4_n, "residual_pp": g4_candidate, "baseline_residual_pp": g4_baseline,
            "bar_pp": G4_BAR_PP, "pass": g4_n > 0 and abs(g4_candidate) <= G4_BAR_PP,
        },
        "G5a": g5("candidate"),
    }  # fmt: skip
    return {
        "chosen": V34_CANDIDATE,
        "guarded": True,
        "months": list(V32_MONTHS),
        "judge_prefix": P375_PREFIX,
        "train_rows": train_rows,
        "fresh_rows": frame.height,
        "fresh_games": int(np.unique(game_id).size),
        "baseline": {
            **blocks["baseline"],
            "coefficients": fits["baseline"][0].tolist(),
            "intercept": fits["baseline"][1],
            "feature_names": list(feature_names("v2")),
        },
        "candidate": {
            **blocks["candidate"],
            "log_loss_ci95": [low_c, high_c],
            "coefficients": fits["candidate"][0].tolist(),
            "intercept": fits["candidate"][1],
            "feature_names": list(feature_names(V34_CANDIDATE)),
        },
        "gates": gates,
        "candidate_ships": all(gates[g]["pass"] for g in ("G1", "G2", "G3", "G4", "G5a")),
        "baseline_eligible": gates["G0"]["pass"],
        "peak_rss_bytes": check_memory(),
        "seconds": time.monotonic() - started,
    }


# G8 and G9, fixed in the plan 2026-12-11 before the sealed month was read.
G9_DISAGREEMENT = 0.10


def load_off_corpus(data_dir: Path, name: str | None = None) -> pl.DataFrame:
    """An off-corpus file, model columns only. Used for G8 and G9 and nothing else.

    Defaults to the 2026-11 month; v3.2 names its re-scored December file.
    """
    path = data_dir / (name or f"positions_v3_{OFF_CORPUS_MONTH}.parquet")
    versions = pl.read_parquet(path, columns=["schema_version"])["schema_version"].unique()
    if versions.to_list() != [2]:
        raise ValueError(f"{path} has schema_version {versions.to_list()}, expected [2]")
    return pl.read_parquet(path, columns=list(COLUMNS))


def reference_predictions(eval_cp: np.ndarray) -> dict[str, np.ndarray]:
    """Lichess formula and Stockfish WDL (default material), as `fit_winprob.py` scores them."""
    unique, inverse = np.unique(eval_cp, return_inverse=True)
    lichess, stockfish = LichessFormula(), StockfishWDL()
    return {
        "lichess": np.array([lichess.predict(int(c)) for c in unique])[inverse],
        "stockfish_wdl": np.array([stockfish.predict(int(c)) for c in unique])[inverse],
    }


def disagreement_check(
    game_id: np.ndarray,
    y: np.ndarray,
    fitted: np.ndarray,
    reference: np.ndarray,
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
) -> dict:
    """G9 for one reference: fitted log-loss strictly lower where the curves differ >= 10pp."""
    region = np.abs(fitted - reference) >= G9_DISAGREEMENT
    n = int(region.sum())
    if n == 0:
        return {"n_region": 0, "share": 0.0, "pass": False}
    fitted_loss = log_loss(y[region], fitted[region])
    reference_loss = log_loss(y[region], reference[region])
    point, low, high = cluster_bootstrap_delta(
        game_id[region],
        row_losses(y[region], fitted[region]),
        row_losses(y[region], reference[region]),
        resamples=resamples,
    )
    return {
        "n_region": n,
        "share": n / y.size,
        "fitted_log_loss": fitted_loss,
        "reference_log_loss": reference_loss,
        "delta": point,
        "delta_ci95": [low, high],
        "pass": fitted_loss < reference_loss,
    }


def require_december_rescore(path: Path) -> None:
    """The v3.2 and later gates require the complete re-scored December draw."""
    from extract_dataset import MONTH_GAME_ID_STRIDE, month_game_id_offset
    from rescore_sf16 import DEPTH, MULTIPV, NETWORK_SHA, SAMPLE_ROWS

    required = [
        "game_id",
        "key",
        "fen",
        "lichess_eval_cp",
        "lichess_is_mate",
        "sf16_sample",
        "sf16_network",
        "sf16_depth",
        "sf16_multipv",
    ]
    if not set(required) <= set(pl.read_parquet_schema(path)):
        raise ValueError("Expected a Stockfish 16 re-score from rescore_sf16.py")
    data = pl.read_parquet(path, columns=required)
    start = month_game_id_offset("2026-12")
    if (
        data.height != SAMPLE_ROWS
        or data["key"].n_unique() != SAMPLE_ROWS
        or data.null_count().to_numpy().any()
        or data["sf16_sample"].n_unique() != 1
        or not (data["sf16_network"] == NETWORK_SHA).all()
        or not (data["sf16_depth"] == DEPTH).all()
        or not (data["sf16_multipv"] == MULTIPV).all()
        or not data["game_id"].is_between(start, start + MONTH_GAME_ID_STRIDE, closed="none").all()
    ):
        raise ValueError("Expected the complete December 2026 Stockfish 16 sample")


def run_offcorpus(data_dir: Path, fits_path: Path, name: str | None = None) -> dict:
    """G8 and G9 on an off-corpus file for C2 and the aligned baseline, with no refit."""
    started = time.monotonic()
    fits = json.loads(fits_path.read_text())
    models = {
        "candidate": (fits["chosen"], fits["candidate"]),
        "baseline": ("v2", fits["baseline"]),
    }
    prior = fits.get("judge_prefix")
    if prior in {P75_PREFIX, P875_PREFIX, P375_PREFIX} or fits.get("guarded"):
        if not name:
            raise ValueError("Specify the December re-score with --offcorpus-file")
        require_december_rescore(data_dir / name)
    filename = name or f"positions_v3_{OFF_CORPUS_MONTH}.parquet"
    frame = load_off_corpus(data_dir, filename)
    y = frame["result"].to_numpy().astype(np.float64)
    game_id = frame["game_id"].to_numpy()
    refs = reference_predictions(frame["eval_cp"].to_numpy())
    region4 = g4_mask(frame["increment"].to_numpy(), frame["stm_clock"].to_numpy())
    out = {}
    for name, (feature_set, fit) in models.items():
        x = design(frame, feature_set)
        if fits.get("guarded"):
            p = predict_guarded(x, np.asarray(fit["coefficients"]), fit["intercept"], feature_set)
        else:
            p = predict(x, np.asarray(fit["coefficients"]), fit["intercept"])
        del x
        block = calibration_block(frame, y, p)
        _, low, high = cluster_bootstrap_delta(game_id, row_losses(y, p), np.zeros_like(y))
        g9 = {ref: disagreement_check(game_id, y, p, q) for ref, q in refs.items()}
        g4_n, g4_res = region_residual_pp(y, p, region4)
        out[name] = {
            "feature_set": feature_set,
            "log_loss": block["log_loss"],
            "log_loss_ci95": [low, high],
            "deciles": block["deciles"],
            "regions": block["regions"],
            "g4_region": {"n": g4_n, "residual_pp": g4_res},
            "G8": {
                "worst_decile_pp": block["worst_decile_pp"],
                "bar_pp": WORST_DECILE_BAR_PP,
                "pass": block["worst_decile_pass"],
            },
            "G9": {**g9, "pass": all(c["pass"] for c in g9.values())},
        }
        out[name]["passes"] = out[name]["G8"]["pass"] and out[name]["G9"]["pass"]
        del p
        gc.collect()
        check_memory()
    eligible = fits.get("baseline_eligible", prior == FRESH_PREFIX)
    ships = (
        "candidate" if fits["candidate_ships"] and out["candidate"]["passes"]
        else "baseline" if eligible and out["baseline"]["passes"]
        else None
    )  # fmt: skip
    return {
        "file": filename,
        "rows": frame.height,
        "games": int(np.unique(game_id).size),
        "reference_log_loss": {ref: log_loss(y, q) for ref, q in refs.items()},
        **out,
        "ships": ships,
        "peak_rss_bytes": check_memory(),
        "seconds": time.monotonic() - started,
    }


def main() -> int:
    global MAX_RSS_BYTES
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--out", default="data/v3_gates_report.json")
    parser.add_argument("--spread-seeds", type=int, default=len(SPREAD_SEEDS))
    parser.add_argument(
        "--mode",
        choices=("gates", "select", "fresh", "offcorpus", "v32", "v33select", "v33", "v34"),
        default="gates",
    )
    parser.add_argument("--chosen", choices=(*V31_CANDIDATES, *V33_CANDIDATES), default=None)
    parser.add_argument("--fits", default="data/v31_fresh_report.json")
    parser.add_argument("--offcorpus-file", default=None)
    parser.add_argument("--max-rss-gb", type=float, default=MAX_RSS_BYTES / 1024**3)
    args = parser.parse_args()
    MAX_RSS_BYTES = int(args.max_rss_gb * 1024**3)
    try:
        if args.mode == "select":
            report = run_selection(Path(args.data_dir))
        elif args.mode == "offcorpus":
            report = run_offcorpus(Path(args.data_dir), Path(args.fits), args.offcorpus_file)
        elif args.mode == "v32":
            report = run_v32(Path(args.data_dir))
        elif args.mode == "v34":
            report = run_v34(Path(args.data_dir))
        elif args.mode == "v33select":
            report = run_v33_selection(Path(args.data_dir))
        elif args.mode == "v33":
            if args.chosen is None:
                parser.error("--mode v33 needs --chosen from --mode v33select")
            report = run_v33(Path(args.data_dir), args.chosen)
        elif args.mode == "fresh":
            if args.chosen is None:
                parser.error("--mode fresh needs --chosen from --mode select")
            report = run_fresh(Path(args.data_dir), args.chosen)
        else:
            report = run(Path(args.data_dir), spread_seeds=tuple(range(args.spread_seeds)))
    except ResourceLimitExceeded as exc:
        print(f"ABORT: {exc}", file=sys.stderr)
        return 2
    Path(args.out).write_text(json.dumps(report, indent=2))
    print(f"wrote {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
