/**
 * Port of `winprob/fit.py:build_features`.
 *
 * The constants and transforms are load-bearing and must not be "tidied": clocks
 * enter through tanh and exp rather than raw seconds so the behaviourally huge
 * 5s-vs-30s difference is not a rounding error next to 5min-vs-10min. Rating is
 * centred at 1600 so the intercept means "a 1600 player".
 */

/** Beyond ten pawns the scale carries no extra behavioural information. */
export const EVAL_CLAMP_CP = 1000;

export const RATING_CENTRE = 1600;
export const RATING_SCALE = 1000;

/** Seconds. 120 for the slope term, 60 for the sharper panic/level term. */
export const SLOPE_CLOCK_TAU = 120;
export const LEVEL_CLOCK_TAU = 60;

function clamp(value: number, low: number, high: number): number {
  return Math.min(Math.max(value, low), high);
}

/** The eight-feature design vector, in `FEATURE_NAMES` order. */
export function buildFeatures(
  evalCp: number,
  stmRating: number,
  oppRating: number,
  stmClock: number,
  oppClock: number,
): number[] {
  const ev = clamp(evalCp, -EVAL_CLAMP_CP, EVAL_CLAMP_CP) / 100;
  const stmR = (stmRating - RATING_CENTRE) / RATING_SCALE;
  const oppR = (oppRating - RATING_CENTRE) / RATING_SCALE;
  const ratingDiff = stmR - oppR;

  const stmC = Math.tanh(Math.max(stmClock, 0) / SLOPE_CLOCK_TAU);
  const oppC = Math.tanh(Math.max(oppClock, 0) / SLOPE_CLOCK_TAU);

  const panic = Math.exp(-Math.max(stmClock, 0) / LEVEL_CLOCK_TAU);
  const oppPanic = Math.exp(-Math.max(oppClock, 0) / LEVEL_CLOCK_TAU);

  return [
    ev,
    ev * stmC,
    ev * stmR,
    ev * oppC,
    ev * ratingDiff,
    panic - oppPanic,
    stmC - oppC,
    ratingDiff,
  ];
}
