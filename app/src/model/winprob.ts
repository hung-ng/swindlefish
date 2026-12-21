import { prepareMovePrediction } from "./movePrediction";
import { forecastOutcome, hasMistakeRisk, hasOutcomes, loadModelV5, loadModelV6, loadModelV61 } from "./forecastV5";
import { COEFFICIENTS, INTERCEPT } from "./coefficients";
import { COEFFICIENTS_V34, INTERCEPT_V34 } from "./coefficientsV34";
import { ACTIVE_CURVE, type CurveVersion } from "./curve";
import { buildFeatures, EVAL_CLAMP_CP } from "./features";
import { buildFeaturesV34, FEATURE_NAMES_V34, isEvalFeature } from "./featuresV34";
import type { HistoryFeatures } from "./featuresV4";
import { scoreBounds, type Side } from "./matingMaterial";
import { treesLogit, type TreeModel } from "./trees";

export interface PracticalInput {
  /** Engine evaluation in centipawns, side-to-move view. Mate scores (±10000) are fine. */
  evalCp: number;
  stmRating: number;
  oppRating: number;
  /** Seconds remaining. */
  stmClock: number;
  oppClock: number;
  /** Set when the evaluation is a forced mate rather than a centipawn score. */
  isMate?: boolean;
  mateMoves?: number;
  site?: "lichess" | "chesscom";
  /** Board state and colour whose expected score these mover-relative inputs describe. */
  fen?: string;
  side?: Side;
  /** TimeControl base and increment, in seconds. */
  baseSeconds?: number;
  increment?: number;
  /**
   * History inputs for the tree models.
   * They use v3.4 when history is unavailable.
   */
  history?: HistoryFeatures;
}

/** Numerically stable logistic: exp() never sees a large positive argument. */
function sigmoid(z: number): number {
  if (z >= 0) return 1 / (1 + Math.exp(-z));
  const expZ = Math.exp(z);
  return expZ / (1 + expZ);
}

function logitV2(input: PracticalInput): number {
  const features = buildFeatures(
    input.evalCp,
    input.stmRating,
    input.oppRating,
    input.stmClock,
    input.oppClock,
    input.isMate ?? false,
  );
  let z = INTERCEPT;
  for (let i = 0; i < features.length; i += 1) {
    z += features[i] * COEFFICIENTS[i];
  }
  return z;
}

const EVAL_MASK_V34 = FEATURE_NAMES_V34.map(isEvalFeature);

/** Time control when the source gave none: a 3+0 game, matching the clock fallback. */
const FALLBACK_BASE_SECONDS = 180;

function logitV34(input: PracticalInput): number {
  const features = buildFeaturesV34(
    input.evalCp,
    input.stmRating,
    input.oppRating,
    input.stmClock,
    input.oppClock,
    input.isMate ?? false,
    input.baseSeconds ?? FALLBACK_BASE_SECONDS,
    input.increment ?? 0,
  );
  return guardedLogit(features, COEFFICIENTS_V34, INTERCEPT_V34, EVAL_MASK_V34);
}

/**
 * The v4 trees, loaded on demand into their own chunk so builds on another curve
 * never download them. Await prepareCurve before assembling a review.
 */
let MODEL_V4: TreeModel | null = null;

export async function loadModelV4(): Promise<TreeModel> {
  if (MODEL_V4 === null) {
    MODEL_V4 = (await import("./modelV4.json")).default as TreeModel;
  }
  return MODEL_V4;
}

export async function prepareCurve(): Promise<void> {
  try {
    if (hasMistakeRisk(ACTIVE_CURVE)) {
      await Promise.all([
        ACTIVE_CURVE === "v6.1" ? loadModelV61() : loadModelV6(),
        prepareMovePrediction().catch((error) => console.warn("Move risk is unavailable.", error)),
      ]);
    }
    if (ACTIVE_CURVE === "v5") await loadModelV5();
    if (ACTIVE_CURVE === "v4") await loadModelV4();
  } catch (error) {
    console.warn("Scoring with v3.4 because the tree model failed to load.", error);
  }
}


/**
 * The v4 inputs in model order, or null when v4 cannot score this input.
 *
 * The eval-dependent inputs come from `input.evalCp`, everything else from the
 * history, so grading can swap in the after-move eval with the history held. The
 * v3.4 logit is computed on the history's clocks, as it was in the fit. A history
 * with a missing clock falls back to v3.4: the fit never saw one. (The review
 * pipeline builds no history at all for a game without a `%clk` tag on every move.)
 */
export function featuresV4(input: PracticalInput): number[] | null {
  const h = input.history;
  if (MODEL_V4 === null) return null;
  if (!h || Number.isNaN(h.stm_clock) || Number.isNaN(h.opp_clock)) return null;
  const isMate = input.isMate ?? false;
  const v34 = logitV34({
    ...input,
    stmRating: h.stm_rating,
    oppRating: h.opp_rating,
    stmClock: h.stm_clock,
    oppClock: h.opp_clock,
    baseSeconds: h.base_seconds,
    increment: h.increment,
  });
  const evalDependent: Record<string, number> = {
    ev_cp: Math.min(EVAL_CLAMP_CP, Math.max(-EVAL_CLAMP_CP, input.evalCp)),
    mate_sign: isMate ? Math.sign(input.evalCp) : 0,
    // The frozen v4 training contract omits mate distance. V5 uses it.
    mate_moves: Number.NaN,
    v34_logit: v34,
  };
  const model = MODEL_V4;
  // build_history_rows stores raw inputs as float32 and the v3.4 logit as float64.
  return model.features.map((name) =>
    name === "v34_logit" ? v34 : Math.fround(evalDependent[name] ?? h[name] ?? Number.NaN),
  );
}

/**
 * The v4 logit with the mate guard (`trees.py:guard_mate`). `mate_sign` is not a
 * monotone input, so on its own the model can score a forced mate below a +1000
 * non-mate eval. A mate for the mover is raised to at least the non-mate score at
 * the eval clamp on the same history, and being mated is lowered to at most it.
 */
function logitV4(input: PracticalInput): number {
  const x = featuresV4(input);
  if (x === null || MODEL_V4 === null) return logitV34(input);
  const logit = treesLogit(MODEL_V4, x);
  const sign = Math.sign(input.evalCp);
  if (!(input.isMate ?? false) || sign === 0) return logit;
  const level = featuresV4({ ...input, isMate: false, evalCp: sign * EVAL_CLAMP_CP });
  if (level === null) return logit;
  const levelLogit = treesLogit(MODEL_V4, level);
  return sign > 0 ? Math.max(logit, levelLogit) : Math.min(logit, levelLogit);
}

/**
 * The logit with the v3.4 no-inversion guarantee (Plan 001).
 *
 * For fixed non-eval inputs the logit is `c + ev * s`, because every eval term is
 * the clamped eval times an eval-free factor and `features[0]` is that eval. Where
 * `s < 0` (the eval part and the eval have opposite signs) the eval part is dropped,
 * so the curve is flat at its level value there and can never fall as the eval
 * rises. Mirrors `fit.py:predict_guarded`.
 */
export function guardedLogit(
  features: readonly number[],
  coefficients: readonly number[],
  intercept: number,
  evalMask: readonly boolean[],
): number {
  let evalPart = 0;
  let rest = intercept;
  for (let i = 0; i < features.length; i += 1) {
    const term = features[i] * coefficients[i];
    if (evalMask[i]) evalPart += term;
    else rest += term;
  }
  return evalPart * features[0] < 0 ? rest : rest + evalPart;
}

/**
 * The input with the mover's clock set to `clock`, for counterfactuals such as the
 * clock tax. v4 reads its clocks from the history, so the history's own clock and
 * clock share move with it; the pace already played (time spent, clock drain) stays.
 */
export function withStmClock(input: PracticalInput, clock: number): PracticalInput {
  const h = input.history;
  if (!h) return { ...input, stmClock: clock };
  const total = clock + h.opp_clock;
  return {
    ...input,
    stmClock: clock,
    history: { ...h, stm_clock: clock, clock_share: total > 0 ? clock / total : 0.5 },
  };
}

/**
 * Expected score for the side to move, in [0, 1].
 *
 * Expected score, not P(win): a draw is genuinely half a point, which is how the
 * curve was fitted.
 */
export function practicalScore(input: PracticalInput, curve: CurveVersion = ACTIVE_CURVE): number {
  if (hasOutcomes(curve)) {
    return forecastOutcome(input, false, curve)?.score ?? practicalScore(input, "v3.4");
  }
  const logit =
    curve === "v4" ? logitV4(input) : curve === "v3.4" ? logitV34(input) : logitV2(input);
  const fitted = sigmoid(logit);
  if (input.fen === undefined || input.side === undefined) return fitted;

  // Deliberate divergence from the Python fit: material was not a fitted feature.
  // This post-prediction clamp enforces only outcomes the rules make impossible.
  const { lo, hi } = scoreBounds(input.fen, input.side);
  return Math.min(hi, Math.max(lo, fitted));
}
