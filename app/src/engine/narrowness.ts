import type { Candidate } from "./stockfish";

/**
 * The thresholds plan 013 §3b measured against. Changing any of them detaches the
 * "narrow" badge from the evidence that justifies showing it.
 */
export const WIN_THRESHOLD_CP = 300;
export const HOLD_THRESHOLD_CP = 150;
export const NARROW_MAX_K = 3;

/** Was the side to move winning here? */
export function isWinning(candidates: Candidate[]): boolean {
  if (candidates.length === 0) return false;
  return Math.max(...candidates.map((c) => c.evalCp)) >= WIN_THRESHOLD_CP;
}

/**
 * k — how many of the engine's candidates preserve the win.
 *
 * The difficulty axis, and the one thing the practical bar cannot see: the fitted
 * curve takes eval, ratings and clocks, so two positions at +400 with identical
 * clocks get identical bars whether one saving move exists or fifteen. Plan 013
 * §3b measured that gap at 28.4% throw rate for k=1 against 1.4% for k≥12.
 *
 * Reported beside the bar rather than folded into it. Plan 013 §5: the probe
 * measured next-move throw rate, not conversion probability, and discounting a
 * calibrated number by an unfitted factor would trade the project's one
 * differentiator for a guess.
 */
export function countWinPreserving(candidates: Candidate[]): number {
  return candidates.filter((c) => c.evalCp >= HOLD_THRESHOLD_CP).length;
}

/** A winning position where few moves hold the win — the "narrow" badge. */
export function isNarrow(candidates: Candidate[]): boolean {
  return isWinning(candidates) && countWinPreserving(candidates) <= NARROW_MAX_K;
}
