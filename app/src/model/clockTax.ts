import { practicalScore, withStmClock, type PracticalInput } from "./winprob";

export interface TaxedPosition {
  input: PracticalInput;
  /** Seconds. The mover's clock in the counterfactual — normally the game's start time. */
  referenceClock: number;
}

/**
 * Expected score the mover gives up purely to their own clock, at this position.
 *
 * The same fitted curve evaluated twice with one input swapped — eval, both
 * ratings and the opponent's clock held fixed. This is deliberately *not* the
 * residual between the practical and engine bars: a player low on time also plays
 * worse chess, so the eval has already absorbed part of the damage, and a residual
 * would count it twice. What this measures is narrower and defensible: the clock
 * term's own contribution at an unchanged position.
 *
 * It is the per-position form of plan 013 §3a's neutralisation experiment, which
 * found that forcing clocks to a fixed value collapses fitted-vs-Lichess
 * disagreement from 17.7% to 0.8% — i.e. the clock is what the curve knows that
 * the engine bar does not.
 *
 * Positive means the clock cost the mover points. Negative means their clock was
 * better than the reference and it earned them points.
 */
export function positionClockTax(input: PracticalInput, referenceClock: number): number {
  const actual = practicalScore(input);
  const counterfactual = practicalScore(withStmClock(input, referenceClock));
  return counterfactual - actual;
}

/** Total expected points lost to the clock across many positions. */
export function totalClockTax(positions: TaxedPosition[]): number {
  return positions.reduce(
    (sum, p) => sum + positionClockTax(p.input, p.referenceClock),
    0,
  );
}
