import { COEFFICIENTS, INTERCEPT } from "./coefficients";
import { buildFeatures } from "./features";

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
}

/** Numerically stable logistic: exp() never sees a large positive argument. */
function sigmoid(z: number): number {
  if (z >= 0) return 1 / (1 + Math.exp(-z));
  const expZ = Math.exp(z);
  return expZ / (1 + expZ);
}

/**
 * Expected score for the side to move, in [0, 1].
 *
 * Expected score, not P(win): a draw is genuinely half a point, which is how the
 * curve was fitted.
 */
export function practicalScore(input: PracticalInput): number {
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
  return sigmoid(z);
}
