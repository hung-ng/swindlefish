"""Fit the human win-probability curve.

The model, following the plan's "logistic in eval whose slope varies with rating
and clock", with one addition the Phase 2 measurement forced:

    score = sigma( slope(rating, clock) * eval  +  level(clock, ratings) )

The plan proposed a **pure slope** effect. Phase 2 showed that is not sufficient:
low clock depresses the score rate on the *winning* side far more than it lifts it
on the losing side (at <1200, `+8` with under 10s scores ~0.36 against ~0.93 with
over 2m). A pure slope model is symmetric about eval=0 by construction and cannot
represent that. The `level` term is what carries it — it is an asymmetry, not a
flattening, and omitting it would bake a known-wrong assumption into the model.

Everything stays linear-in-parameters inside a logistic, so the fit is convex, has
no initialisation or convergence risk, and produces coefficients that can be read
and reasoned about. That interpretability is worth more here than a marginal
accuracy gain (plan 001 Phase 3, "Model family").

Feature design notes:

- Clock enters through `tanh(clock / 120)` and `exp(-clock / 60)` rather than raw
  seconds. Raw seconds would make the fit dominated by the difference between a
  5-minute and a 10-minute clock, which is behaviourally negligible, while the
  behaviourally enormous 5s-vs-30s difference would be a rounding error.
- Rating is centred at 1600 and scaled by 1000 so coefficients are O(1) and the
  intercept means "a 1600 player", not "a 0-rated player".
- Eval is clamped to +/-1000cp before scaling. Beyond ten pawns the distinction
  between +10 and +100 is meaningless for a human, and mate scores arrive as
  +/-10000, which would otherwise dominate the fit entirely.

**Reading the coefficients.** `panic` and `clock_level` are two transforms of the
same underlying quantity and correlate at ~0.985, so the fit distributes the clock
effect between them in a way that is not individually stable — on synthetic data
with known truth the pair can be off by ~0.13 each while predictions stay exact to
five decimals. Their *sum* is what is identified, and predictions and calibration
are unaffected. Judge the clock effect from the plotted curves, not from either
coefficient alone.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

# Evaluations are clamped here before entering the model. Ten pawns is already
# decisive; past it the scale carries no extra behavioural information.
EVAL_CLAMP_CP = 1000.0

RATING_CENTRE = 1600.0
RATING_SCALE = 1000.0

# Time constants, in seconds, for the two clock transforms. 120s for the slope
# term (the scale over which time trouble stops mattering) and 60s for the level
# term (the sharper scale over which panic sets in).
SLOPE_CLOCK_TAU = 120.0
LEVEL_CLOCK_TAU = 60.0

# The scramble scale. The 60s/120s pair above resolves 60-vs-120s finely and 3-vs-10s
# barely at all, which is backwards: measured residuals show the model is wrong by
# -14.5pp on winning positions under 10 seconds and correct within 0.1pp above 20.
# 15s gives the fit a basis function that can actually turn inside that band.
SCRAMBLE_CLOCK_TAU = 15.0

FEATURE_NAMES = (
    "eval",
    "eval:clock",
    "eval:rating",
    "eval:opp_clock",
    "eval:rating_diff",
    "panic",
    "clock_level",
    "rating_diff",
    # Added in ADR 018. The first eight keep their positions so a refit diff stays
    # auditable and so `coefficients.ts` can be compared index-by-index.
    "eval:scramble",
    "scramble_level",
    "mate",
    "mate:panic",
    "mate:scramble",
    "eval:rating2",
)

# Plan 001 step 2 (curve v3). Appended after index 13 so a refit diff against v2
# stays index-comparable, as ADR 018 did. Selected with `feature_set="v3"`; the
# default stays "v2", so shipped coefficients and the app goldens are untouched.
FEATURE_NAMES_V3 = (
    *FEATURE_NAMES,
    "base_fraction",
    "eval:base_fraction",
)

# Plan 001 v3.1 candidates, pre-registered 2026-12-11 after v3 core failed the
# winning-scramble region: a raw-clock (no increment credit) flag pair at a 5s scale.
# "v3_flag_inc" writes the pair once for increment 0 and once for increment > 0.
FLAG_CLOCK_TAU = 5.0
FEATURE_NAMES_V3_FLAG = (*FEATURE_NAMES_V3, "eval:flag", "flag_level")
FEATURE_NAMES_V3_FLAG_INC = (
    *FEATURE_NAMES_V3,
    "eval:flag:no_inc",
    "flag_level:no_inc",
    "eval:flag:inc",
    "flag_level:inc",
)

# Plan 001 v3.3 candidates, pre-registered 2026-12-12 after v3.2 missed the
# winning-scramble bar. The monotone constraint was lifting every low-clock slope
# because the linear form inverts at ratings 800-1200 with both clocks <= 5s and no
# increment. E1 lets the low-clock flattening vary with rating; E2 lets it depend on
# both players being short; E3 has both, E1's first.
FEATURE_NAMES_V3_FLAG_INC_R = (*FEATURE_NAMES_V3_FLAG_INC, "eval:flag:no_inc:rating")
FEATURE_NAMES_V3_FLAG_INC_M = (*FEATURE_NAMES_V3_FLAG_INC, "eval:mutual_flag:no_inc")
FEATURE_NAMES_V3_FLAG_INC_RM = (
    *FEATURE_NAMES_V3_FLAG_INC,
    "eval:flag:no_inc:rating",
    "eval:mutual_flag:no_inc",
)

FEATURE_SETS = {
    "v2": FEATURE_NAMES,
    "v3": FEATURE_NAMES_V3,
    "v3_flag": FEATURE_NAMES_V3_FLAG,
    "v3_flag_inc": FEATURE_NAMES_V3_FLAG_INC,
    "v3_flag_inc_r": FEATURE_NAMES_V3_FLAG_INC_R,
    "v3_flag_inc_m": FEATURE_NAMES_V3_FLAG_INC_M,
    "v3_flag_inc_rm": FEATURE_NAMES_V3_FLAG_INC_RM,
}

# Increment credit, fixed by Plan 001 before measurement: every v3 clock transform
# reads `clock + 40 * increment`, the same 40-move horizon Lichess uses to classify
# a time control.
INCREMENT_CREDIT_MOVES = 40.0

# The base fraction `clock / base` is clipped to [0, 1.5]. Lichess allows base 0
# with increment (for example 0+1), so the denominator is at least 15s.
BASE_FRACTION_CAP = 1.5
BASE_FRACTION_MIN_BASE = 15.0


def feature_names(feature_set: str = "v2") -> tuple[str, ...]:
    """Column names for `feature_set`, in design-matrix order."""
    if feature_set not in FEATURE_SETS:
        raise ValueError(
            f"unknown feature_set {feature_set!r}; expected one of {sorted(FEATURE_SETS)}"
        )
    return FEATURE_SETS[feature_set]


def _sigmoid(z: np.ndarray) -> np.ndarray:
    # Branchless stable sigmoid: exp() never sees a large positive argument.
    out = np.empty_like(z)
    positive = z >= 0
    out[positive] = 1.0 / (1.0 + np.exp(-z[positive]))
    exp_z = np.exp(z[~positive])
    out[~positive] = exp_z / (1.0 + exp_z)
    return out


def build_features(
    eval_cp: np.ndarray,
    stm_rating: np.ndarray,
    opp_rating: np.ndarray,
    stm_clock: np.ndarray,
    opp_clock: np.ndarray,
    is_mate: np.ndarray | None = None,
    *,
    feature_set: str = "v2",
    base_seconds: np.ndarray | None = None,
    increment: np.ndarray | None = None,
) -> np.ndarray:
    """Assemble the design matrix. Shared by fitting and prediction.

    Kept as one function so a feature added for the fit cannot silently go missing
    at predict time — the classic way a fitted model quietly degrades.

    The browser applies a rules-derived mating-material bound after prediction.
    It deliberately does not enter this fitted feature function: the bound adds
    no parameter, and the committed no-FEN goldens continue to test the pure port.

    `is_mate` marks forced mates, whose eval arrives as +/-10000 and would otherwise
    be clamped to exactly the same input as a ten-pawn deficit. The outcomes differ
    (0.091 actual against 0.133 predicted when mated), so mate gets its own level
    shift and its own clock response rather than inheriting the centipawn curve's
    survival credit. Defaults to all-False so existing callers keep working; the
    three mate features are then identically zero.

    `feature_set="v3"` (Plan 001 step 2) needs `base_seconds` and `increment`. Every
    clock transform then reads `clock + 40 * increment` for both players, and two
    columns follow index 13: `clip(stm/b, 0, 1.5) - clip(opp/b, 0, 1.5)` and
    `ev * clip(stm/b, 0, 1.5)`, with `b = max(base, 15)` and the raw clocks. The
    default "v2" rejects both arguments, so it cannot be fed them by mistake.
    """
    feature_names(feature_set)
    raw_stm_clock = stm_clock
    raw_opp_clock = opp_clock
    if feature_set == "v2":
        if base_seconds is not None or increment is not None:
            raise ValueError("base_seconds and increment apply only to feature_set='v3'")
    else:
        if base_seconds is None:
            raise ValueError("feature_set='v3' needs base_seconds")
        if increment is None:
            raise ValueError("feature_set='v3' needs increment")
        credit = INCREMENT_CREDIT_MOVES * np.asarray(increment, dtype=np.float64)
        stm_clock = np.asarray(stm_clock, dtype=np.float64) + credit
        opp_clock = np.asarray(opp_clock, dtype=np.float64) + credit

    ev = np.clip(eval_cp.astype(np.float64), -EVAL_CLAMP_CP, EVAL_CLAMP_CP) / 100.0
    stm_r = (stm_rating.astype(np.float64) - RATING_CENTRE) / RATING_SCALE
    opp_r = (opp_rating.astype(np.float64) - RATING_CENTRE) / RATING_SCALE
    rating_diff = stm_r - opp_r

    stm_c = np.tanh(np.maximum(stm_clock, 0.0) / SLOPE_CLOCK_TAU)
    opp_c = np.tanh(np.maximum(opp_clock, 0.0) / SLOPE_CLOCK_TAU)

    # Panic: ~1 when the mover is nearly out of time, ~0 with time to spare. This
    # is the level term. Its opposite number for the opponent enters with the
    # reverse sign, since their time trouble helps the mover.
    panic = np.exp(-np.maximum(stm_clock, 0.0) / LEVEL_CLOCK_TAU)
    opp_panic = np.exp(-np.maximum(opp_clock, 0.0) / LEVEL_CLOCK_TAU)

    # The scramble pair, at the sharper 15s scale.
    stm_scramble = np.tanh(np.maximum(stm_clock, 0.0) / SCRAMBLE_CLOCK_TAU)
    stm_scramble_level = np.exp(-np.maximum(stm_clock, 0.0) / SCRAMBLE_CLOCK_TAU)
    opp_scramble_level = np.exp(-np.maximum(opp_clock, 0.0) / SCRAMBLE_CLOCK_TAU)

    # Signed mate indicator: +1 mating, -1 mated against, 0 otherwise. Taking the
    # sign from the (pre-clamp) eval keeps the one point-of-view convention the
    # whole pipeline relies on.
    if is_mate is None:
        mate_sign = np.zeros_like(ev)
    else:
        mate_sign = np.where(is_mate, np.sign(eval_cp.astype(np.float64)), 0.0)

    # Rating curvature. Residuals against the v1 curve change sign at both ends of
    # the rating range (-0.51pp under 1000, +0.74pp at 1300-1600, -1.15pp at
    # 1900-2200), which a single linear term cannot represent. Entered as a slope
    # term so it vanishes at ev = 0 and cannot disturb the symmetry guarantee.
    rating_sq = stm_r**2

    columns = [
        ev,
        ev * stm_c,
        ev * stm_r,
        ev * opp_c,
        ev * rating_diff,
        panic - opp_panic,
        stm_c - opp_c,
        rating_diff,
        ev * stm_scramble,
        stm_scramble_level - opp_scramble_level,
        mate_sign,
        mate_sign * panic,
        mate_sign * stm_scramble_level,
        ev * rating_sq,
    ]
    if feature_set != "v2":
        denominator = np.maximum(np.asarray(base_seconds, dtype=np.float64), BASE_FRACTION_MIN_BASE)
        stm_fraction = np.clip(
            np.asarray(raw_stm_clock, dtype=np.float64) / denominator, 0.0, BASE_FRACTION_CAP
        )
        opp_fraction = np.clip(
            np.asarray(raw_opp_clock, dtype=np.float64) / denominator, 0.0, BASE_FRACTION_CAP
        )
        columns += [stm_fraction - opp_fraction, ev * stm_fraction]
    if feature_set.startswith("v3_flag"):
        stm_flag = np.exp(
            -np.maximum(np.asarray(raw_stm_clock, dtype=np.float64), 0.0) / FLAG_CLOCK_TAU
        )
        opp_flag = np.exp(
            -np.maximum(np.asarray(raw_opp_clock, dtype=np.float64), 0.0) / FLAG_CLOCK_TAU
        )
        pair = [ev * stm_flag, stm_flag - opp_flag]
        if feature_set == "v3_flag":
            columns += pair
        else:
            no_increment = (np.asarray(increment) == 0).astype(np.float64)
            columns += [c * no_increment for c in pair] + [c * (1.0 - no_increment) for c in pair]
            names = FEATURE_SETS[feature_set]
            if "eval:flag:no_inc:rating" in names:
                columns.append(ev * stm_flag * no_increment * stm_r)
            if "eval:mutual_flag:no_inc" in names:
                columns.append(ev * stm_flag * opp_flag * no_increment)
    return np.column_stack(columns)


@dataclass
class FitResult:
    """Fitted coefficients plus the metadata needed to reproduce and audit them."""

    coefficients: list[float]
    intercept: float
    feature_names: list[str]
    n_train: int
    n_test: int
    n_train_games: int
    n_test_games: int
    train_log_loss: float
    test_log_loss: float

    def to_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2))

    @classmethod
    def from_json(cls, path: Path) -> FitResult:
        return cls(**json.loads(path.read_text()))


def split_by_game(
    game_id: np.ndarray, test_fraction: float = 0.2, seed: int = 0
) -> tuple[np.ndarray, np.ndarray]:
    """Boolean masks splitting rows by **game**, never by position.

    Positions within a game share an outcome and are highly correlated, so a
    position-wise split puts near-duplicate rows on both sides of the boundary and
    inflates every held-out metric. Plan 001 Phase 3 calls this out explicitly.
    """
    unique = np.unique(game_id)
    rng = np.random.default_rng(seed)
    shuffled = rng.permutation(unique)
    n_test = int(len(shuffled) * test_fraction)
    test_games = set(shuffled[:n_test].tolist())

    is_test = np.fromiter((int(g) in test_games for g in game_id), dtype=bool, count=len(game_id))
    return ~is_test, is_test


def log_loss(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Binary cross-entropy, tolerant of the 0.5 targets that draws produce."""
    eps = 1e-12
    p = np.clip(y_pred, eps, 1.0 - eps)
    return float(-np.mean(y_true * np.log(p) + (1.0 - y_true) * np.log(1.0 - p)))


def fit(
    features: np.ndarray,
    target: np.ndarray,
    *,
    l2: float = 1e-6,
    max_iter: int = 100,
    tol: float = 1e-8,
) -> tuple[np.ndarray, float]:
    """Fit logistic regression by Newton-IRLS. Returns `(coefficients, intercept)`.

    Written directly rather than using scikit-learn because the target is a
    *continuous* expected score in {0, 0.5, 1} — draws are genuinely half a point,
    not a third class and not a coin flip to be resampled. `LogisticRegression`
    requires integer labels and would force draws to be discarded or duplicated,
    both of which distort exactly the region Phase 2 showed matters most.

    The likelihood is convex, so Newton converges in a handful of iterations from
    a zero start with no tuning.
    """
    n_samples, n_features = features.shape
    design = np.column_stack([features, np.ones(n_samples)])
    weights = np.zeros(n_features + 1)

    # Ridge on the slopes only. The intercept is left unpenalised so a genuinely
    # skewed dataset is not silently pulled toward 50%.
    penalty = np.full(n_features + 1, l2)
    penalty[-1] = 0.0

    for _ in range(max_iter):
        z = design @ weights
        p = _sigmoid(z)
        gradient = design.T @ (p - target) + penalty * weights

        # IRLS weights. Floored: p*(1-p) underflows in saturated regions and would
        # make the Hessian singular.
        w = np.maximum(p * (1.0 - p), 1e-10)
        hessian = (design * w[:, None]).T @ design + np.diag(penalty)

        try:
            step = np.linalg.solve(hessian, gradient)
        except np.linalg.LinAlgError:
            step = np.linalg.lstsq(hessian, gradient, rcond=None)[0]

        weights -= step
        if np.max(np.abs(step)) < tol:
            break

    return weights[:-1], float(weights[-1])


# The rating x clock grid the no-inversion constraint is enforced on, and the eval
# step it is enforced at. Mirrors the acceptance grid in `scripts/fit_winprob.py`
# deliberately: the constraint and the acceptance check must not be able to drift
# apart, or the fit would be optimising something the gate does not measure.
MONOTONE_RATINGS = (800, 1200, 1600, 2000, 2400, 2800)
MONOTONE_CLOCKS = (1.0, 5.0, 15.0, 60.0, 300.0, 1800.0)
MONOTONE_EVAL_STEP_CP = 50

# The v3 grid adds the two time-control axes the v3 features read. Plan 001 fixes
# G5 on "the existing grid" but v3 has no value there for increment or base, so
# these are a choice, not a measurement: increments 0, 2 (G4's threshold), 10 and
# 60; bases 0 (denominator 15s, the largest fraction for a given clock) through
# 10800 (180 minutes, the smallest). The eval slope is affine in the fraction at a
# fixed credited clock, so the two base extremes bound every base between them.
MONOTONE_INCREMENTS = (0, 2, 10, 60)
MONOTONE_BASES = (0, 60, 180, 600, 1800, 10800)

# Penalty weight and the headroom each step must clear. The margin matters as much
# as the weight: a squared hinge at margin ~0 stops pushing the moment a step is
# barely positive, which leaves the coarser acceptance grid (100cp steps) still able
# to dip. Both were chosen by sweep — 100/0.01 is the first pair that clears the
# whole grid, at a held-out log-loss cost of 0.00013.
MONOTONE_PENALTY = 100.0
MONOTONE_MARGIN = 0.01


def monotone_constraint_rows(feature_set: str = "v2") -> np.ndarray:
    """Feature *deltas* for one eval step, across the grid. Want `D @ w >= 0`.

    Each row is `features(cp + step) - features(cp)` at fixed rating and clock, so a
    non-negative dot product with the coefficients is exactly "the curve does not go
    backwards here". Mate rows are excluded: the mate features are a step function in
    a different variable, not part of the eval curve.

    "v3" repeats the grid for every `MONOTONE_INCREMENTS` x `MONOTONE_BASES` pair.
    """
    feature_names(feature_set)
    if feature_set != "v2":
        return _monotone_constraint_rows_v3(feature_set)
    cps = np.arange(-1000, 1001, MONOTONE_EVAL_STEP_CP)
    lower, upper = [], []
    for rating in MONOTONE_RATINGS:
        for clock in MONOTONE_CLOCKS:
            n = len(cps)
            block = build_features(
                cps,
                np.full(n, rating),
                np.full(n, rating),
                np.full(n, clock, dtype=np.float64),
                np.full(n, clock, dtype=np.float64),
                np.zeros(n, dtype=bool),
            )
            lower.append(block[:-1])
            upper.append(block[1:])
    return np.vstack(upper) - np.vstack(lower)


def _monotone_constraint_rows_v3(feature_set: str = "v3") -> np.ndarray:
    cps = np.arange(-1000, 1001, MONOTONE_EVAL_STEP_CP)
    n = len(cps)
    blocks = []
    for rating in MONOTONE_RATINGS:
        for clock in MONOTONE_CLOCKS:
            for increment in MONOTONE_INCREMENTS:
                for base in MONOTONE_BASES:
                    block = build_features(
                        cps,
                        np.full(n, rating),
                        np.full(n, rating),
                        np.full(n, clock, dtype=np.float64),
                        np.full(n, clock, dtype=np.float64),
                        np.zeros(n, dtype=bool),
                        feature_set=feature_set,
                        base_seconds=np.full(n, base),
                        increment=np.full(n, increment),
                    )
                    blocks.append(block[1:] - block[:-1])
    return np.vstack(blocks)


def fit_monotone(
    features: np.ndarray,
    target: np.ndarray,
    *,
    penalty: float = MONOTONE_PENALTY,
    margin: float = MONOTONE_MARGIN,
    max_iter: int = 1500,
    constraint_rows: np.ndarray | None = None,
    feature_set: str = "v2",
) -> tuple[np.ndarray, float]:
    """Fit under a **no-inversion** constraint. Returns `(coefficients, intercept)`.

    This is not a shape constraint and deliberately not a smoothness one. Measured on
    the fitting corpus, the outcome curve at <=1000 rated with <10s really is nearly
    flat — 0.234 down ten pawns against 0.375 up ten pawns, n~5,900 — and the fit is
    allowed to say so. What it may not do is *invert*: report a lost position as
    better than a won one. The unconstrained 14-feature fit did exactly that at
    sparse corners, predicting 69.6% when down ten pawns at rating 800 with 1s, on
    0.24% support.

    Implemented as a squared hinge on grid slopes rather than a hard constraint: the
    objective stays smooth, so L-BFGS converges reliably and — unlike the stochastic
    alternative — the result is exactly reproducible, which `coefficients.ts` and
    `goldens.json` depend on.

    Starts from the unconstrained Newton-IRLS solution, so when no constraint binds
    it returns essentially that fit.

    `feature_set` picks the default grid when `constraint_rows` is not given; it
    must match the set that built `features`.
    """
    from scipy.optimize import minimize

    n_samples = features.shape[0]
    design = np.column_stack([features, np.ones(n_samples)])
    constraint = (
        monotone_constraint_rows(feature_set)
        if constraint_rows is None
        else np.asarray(constraint_rows, dtype=np.float64)
    )
    if constraint.ndim != 2 or constraint.shape[1] != features.shape[1]:
        actual = constraint.shape[1] if constraint.ndim == 2 else "not 2D"
        raise ValueError(
            f"constraint columns must match {features.shape[1]} features; got {actual}"
        )
    # The intercept cancels in a difference of feature vectors, so it gets a zero
    # column rather than being dropped — keeps the vector shapes aligned.
    constraint = np.column_stack([constraint, np.zeros(len(constraint))])
    n_constraints = len(constraint)

    start_coefficients, start_intercept = fit(features, target)
    start = np.concatenate([start_coefficients, [start_intercept]])

    def objective(weights: np.ndarray) -> tuple[float, np.ndarray]:
        p = _sigmoid(design @ weights)
        clipped = np.clip(p, 1e-12, 1.0 - 1e-12)
        loss = -np.mean(target * np.log(clipped) + (1.0 - target) * np.log(1.0 - clipped))
        gradient = design.T @ (p - target) / n_samples

        slack = constraint @ weights
        violated = slack < margin
        if violated.any():
            shortfall = margin - slack[violated]
            loss += penalty * np.sum(shortfall**2) / n_constraints
            gradient -= 2.0 * penalty * (constraint[violated].T @ shortfall) / n_constraints
        return loss, gradient

    result = minimize(
        objective,
        start,
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": max_iter, "ftol": 1e-14, "gtol": 1e-10},
    )
    return result.x[:-1], float(result.x[-1])


# Plan 001 v3.4, pre-registered 2026-12-12. The v3 grid above left holes: no clock
# below 1s or between 1s and 5s, no increment between 0 and 2, ratings only 800-2800,
# and both clocks equal. E1 inverted on 1,030 real positions inside them. This grid
# fills them; the prediction-time guarantee below covers whatever a finite grid and
# a soft penalty still miss.
DENSE_RATINGS = (400, 800, 1200, 1600, 2000, 2400, 2800, 3200)
DENSE_STM_CLOCKS = (0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 30.0, 60.0, 300.0, 1800.0)
DENSE_OPP_CLOCKS = (0.0, 2.0, 10.0, 60.0, 1800.0)
DENSE_INCREMENTS = (0, 1, 2, 5, 10, 60)
DENSE_BASES = (0, 60, 180, 600, 1800, 10800)


def dense_constraint_rows(feature_set: str = "v3_flag_inc_r") -> np.ndarray:
    """Eval-step feature deltas on the v3.4 dense grid. Want `D @ w >= 0`.

    "v2" has no time-control inputs, so its grid drops the increment and base axes.
    """
    feature_names(feature_set)
    cps = np.arange(-1000, 1001, MONOTONE_EVAL_STEP_CP, dtype=np.float64)
    n = len(cps)
    time_controls = (
        [(None, None)]
        if feature_set == "v2"
        else [(i, b) for i in DENSE_INCREMENTS for b in DENSE_BASES]
    )
    blocks = []
    for rating in DENSE_RATINGS:
        for stm_clock in DENSE_STM_CLOCKS:
            for opp_clock in DENSE_OPP_CLOCKS:
                for increment, base in time_controls:
                    extra = (
                        {}
                        if increment is None
                        else {"base_seconds": np.full(n, base), "increment": np.full(n, increment)}
                    )
                    block = build_features(
                        cps,
                        np.full(n, rating, dtype=np.float64),
                        np.full(n, rating, dtype=np.float64),
                        np.full(n, stm_clock),
                        np.full(n, opp_clock),
                        np.zeros(n, dtype=bool),
                        feature_set=feature_set,
                        **extra,
                    )
                    blocks.append(block[1:] - block[:-1])
    return np.vstack(blocks)


def eval_columns(feature_set: str = "v2") -> np.ndarray:
    """Boolean mask of the eval terms: each is the clamped eval times an eval-free factor."""
    return np.array([name.startswith("eval") for name in feature_names(feature_set)])


def predict_guarded(
    features: np.ndarray, coefficients: np.ndarray, intercept: float, feature_set: str
) -> np.ndarray:
    """`predict` with the v3.4 no-inversion guarantee.

    For fixed non-eval inputs the logit is `c + ev * s`, because every eval term is
    `ev` times a factor that does not depend on the eval (column 0 is `ev` itself).
    Where `s < 0`, which is where the eval part and `ev` have opposite signs, the
    eval part is dropped and the curve is flat at its level value. So a prediction
    can never fall as the eval rises, on any input, mate rows included.
    """
    mask = eval_columns(feature_set)
    coefficients = np.asarray(coefficients, dtype=np.float64)
    eval_part = features[:, mask] @ coefficients[mask]
    rest = features[:, ~mask] @ coefficients[~mask]
    ev = features[:, 0]
    eval_part = np.where(eval_part * ev < 0.0, 0.0, eval_part)
    return _sigmoid(intercept + rest + eval_part)


def predict(features: np.ndarray, coefficients: np.ndarray, intercept: float) -> np.ndarray:
    """Expected score for each row."""
    return _sigmoid(features @ coefficients + intercept)


def predict_one(
    coefficients: np.ndarray,
    intercept: float,
    eval_cp: int,
    stm_rating: int,
    opp_rating: int,
    stm_clock: float,
    opp_clock: float,
    is_mate: bool = False,
) -> float:
    """Single-position prediction, for the `WinProbModel` implementation."""
    features = build_features(
        np.array([eval_cp]),
        np.array([stm_rating]),
        np.array([opp_rating]),
        np.array([stm_clock]),
        np.array([opp_clock]),
        np.array([is_mate]),
    )
    return float(predict(features, coefficients, intercept)[0])


def reliability(
    y_true: np.ndarray, y_pred: np.ndarray, n_bins: int = 10
) -> list[tuple[float, float, int]]:
    """Reliability curve as `(mean_predicted, mean_observed, count)` per decile.

    Deciles of the *predicted* distribution rather than fixed-width bins, so each
    bin holds a comparable number of rows and the tails are not one-sample noise.
    """
    edges = np.quantile(y_pred, np.linspace(0.0, 1.0, n_bins + 1))
    edges[0], edges[-1] = -np.inf, np.inf

    out = []
    for i in range(n_bins):
        mask = (y_pred >= edges[i]) & (y_pred < edges[i + 1])
        if mask.sum() == 0:
            continue
        out.append((float(y_pred[mask].mean()), float(y_true[mask].mean()), int(mask.sum())))
    return out


def max_calibration_error(reliability_curve: list[tuple[float, float, int]]) -> float:
    """Largest gap between predicted and observed, in percentage points."""
    if not reliability_curve:
        return math.inf
    return max(abs(pred - obs) for pred, obs, _ in reliability_curve) * 100.0
