import { COEFFICIENTS, buildFeatures, type PracticalInput } from "@swindlefish/shared";

/** Indices into FEATURE_NAMES that are not purely evaluation-driven. */
const CLOCK_FEATURES = [1, 3, 5, 6];
const RATING_FEATURES = [2, 4, 7];

/** A driver must carry this share of the non-eval contribution to be named. */
const DOMINANCE = 0.6;

/** Below this, the whole non-eval signal is too small to be worth a sentence. */
const MIN_CONTRIBUTION = 0.08;

export function formatClock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(whole / 60);
  const rest = whole % 60;
  return `${minutes}:${rest.toString().padStart(2, "0")}`;
}

/**
 * Name the input driving the gap between the practical and engine readings.
 *
 * The driver is selected by its contribution to z, not by whichever raw clock
 * or rating difference looks largest. Pure evaluation features are excluded
 * because the engine reading already carries the evaluation.
 */
export function divergenceReason(input: PracticalInput): string | null {
  const features = buildFeatures(
    input.evalCp,
    input.stmRating,
    input.oppRating,
    input.stmClock,
    input.oppClock,
  );

  const magnitude = (indices: number[]): number =>
    indices.reduce((sum, index) => sum + Math.abs(features[index] * COEFFICIENTS[index]), 0);

  const clock = magnitude(CLOCK_FEATURES);
  const rating = magnitude(RATING_FEATURES);
  const total = clock + rating;

  if (total < MIN_CONTRIBUTION) return null;

  if (clock / total >= DOMINANCE) {
    const stm = formatClock(input.stmClock);
    const opp = formatClock(input.oppClock);
    if (input.stmClock < input.oppClock) return `Behind on time — ${stm} against ${opp}.`;
    if (input.stmClock > input.oppClock) return `Ahead on time — ${stm} against ${opp}.`;
    return null;
  }

  if (rating / total >= DOMINANCE) {
    const points = Math.round(Math.abs(input.stmRating - input.oppRating));
    if (points === 0) return null;
    const direction = input.stmRating < input.oppRating ? "below" : "above";
    return `Rated ${points} ${direction} your opponent.`;
  }

  return null;
}
