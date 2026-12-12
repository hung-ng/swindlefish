/**
 * Port of `winprob/fit.py:build_features` for `feature_set="v3_flag_inc_r"`, the
 * Plan 001 v3.4 curve (ADR 025). Pinned to Python by `featureGoldens.json`.
 *
 * Three changes on top of the v2 design, all from Plan 001:
 * - every v2 clock transform reads the increment-credited clock
 *   `clock + 40 * increment`, so a 2+1 game at 5s is not scored like 5s at 3+0;
 * - the base fraction `clock / max(base, 15)`, clipped to [0, 1.5], on raw clocks;
 * - a raw-clock flag scale (`exp(-clock / 5)`), split by whether the game has an
 *   increment, plus one term that lets the low-clock eval slope vary with rating.
 */
import { buildFeatures, EVAL_CLAMP_CP, RATING_CENTRE, RATING_SCALE } from "./features";

/** Order matches `fit.py:FEATURE_NAMES_V3_FLAG_INC_R`. */
export const FEATURE_NAMES_V34 = [
  "eval",
  "eval:clock",
  "eval:rating",
  "eval:opp_clock",
  "eval:rating_diff",
  "panic",
  "clock_level",
  "rating_diff",
  "eval:scramble",
  "scramble_level",
  "mate",
  "mate:panic",
  "mate:scramble",
  "eval:rating2",
  "base_fraction",
  "eval:base_fraction",
  "eval:flag:no_inc",
  "flag_level:no_inc",
  "eval:flag:inc",
  "flag_level:inc",
  "eval:flag:no_inc:rating",
] as const;

/** Lichess's 40-move horizon for classifying a time control. */
export const INCREMENT_CREDIT_MOVES = 40;
export const BASE_FRACTION_CAP = 1.5;
/** Lichess allows base 0 with increment (0+1), so the denominator has a floor. */
export const BASE_FRACTION_MIN_BASE = 15;
/** The raw-clock flag scale, in seconds. */
export const FLAG_CLOCK_TAU = 5;

/**
 * Every eval term is the clamped eval times a factor that does not depend on the
 * eval. The no-inversion guarantee in `winprob.ts` relies on exactly this.
 */
export function isEvalFeature(name: string): boolean {
  return name.startsWith("eval");
}

function clip(value: number, low: number, high: number): number {
  return Math.min(Math.max(value, low), high);
}

/** The 21-feature design vector, in `FEATURE_NAMES_V34` order. */
export function buildFeaturesV34(
  evalCp: number,
  stmRating: number,
  oppRating: number,
  stmClock: number,
  oppClock: number,
  isMate: boolean,
  baseSeconds: number,
  increment: number,
): number[] {
  const credit = INCREMENT_CREDIT_MOVES * increment;
  // The v2 block on credited clocks, as `build_features` computes it for v3 sets.
  const v2 = buildFeatures(
    evalCp,
    stmRating,
    oppRating,
    stmClock + credit,
    oppClock + credit,
    isMate,
  );

  const ev = clip(evalCp, -EVAL_CLAMP_CP, EVAL_CLAMP_CP) / 100;
  const stmR = (stmRating - RATING_CENTRE) / RATING_SCALE;

  // Base fraction and flag terms read the raw clocks.
  const denominator = Math.max(baseSeconds, BASE_FRACTION_MIN_BASE);
  const stmFraction = clip(stmClock / denominator, 0, BASE_FRACTION_CAP);
  const oppFraction = clip(oppClock / denominator, 0, BASE_FRACTION_CAP);

  const stmFlag = Math.exp(-Math.max(stmClock, 0) / FLAG_CLOCK_TAU);
  const oppFlag = Math.exp(-Math.max(oppClock, 0) / FLAG_CLOCK_TAU);
  const noIncrement = increment === 0 ? 1 : 0;
  const evalFlag = ev * stmFlag;
  const flagLevel = stmFlag - oppFlag;

  return [
    ...v2,
    stmFraction - oppFraction,
    ev * stmFraction,
    evalFlag * noIncrement,
    flagLevel * noIncrement,
    evalFlag * (1 - noIncrement),
    flagLevel * (1 - noIncrement),
    ev * stmFlag * noIncrement * stmR,
  ];
}
