import { COEFFICIENTS, INTERCEPT } from "./coefficients";
import { COEFFICIENTS_V34, INTERCEPT_V34 } from "./coefficientsV34";
import { ACTIVE_CURVE, type CurveVersion } from "./curve";
import { buildFeatures } from "./features";
import { buildFeaturesV34, FEATURE_NAMES_V34, isEvalFeature } from "./featuresV34";
import { scoreBounds, type Side } from "./matingMaterial";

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
  /** Board state and colour whose expected score these mover-relative inputs describe. */
  fen?: string;
  side?: Side;
  /** TimeControl base and increment, in seconds. Read only by the v3.4 curve. */
  baseSeconds?: number;
  increment?: number;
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
 * Expected score for the side to move, in [0, 1].
 *
 * Expected score, not P(win): a draw is genuinely half a point, which is how the
 * curve was fitted.
 */
export function practicalScore(input: PracticalInput, curve: CurveVersion = ACTIVE_CURVE): number {
  const fitted = sigmoid(curve === "v3.4" ? logitV34(input) : logitV2(input));
  if (input.fen === undefined || input.side === undefined) return fitted;

  // Deliberate divergence from the Python fit: material was not a fitted feature.
  // This post-prediction clamp enforces only outcomes the rules make impossible.
  const { lo, hi } = scoreBounds(input.fen, input.side);
  return Math.min(hi, Math.max(lo, fitted));
}
