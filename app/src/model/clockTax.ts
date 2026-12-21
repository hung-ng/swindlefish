import { ACTIVE_CURVE } from "./curve";
import { forecastOutcome, hasOutcomes } from "./forecastV5";
import { practicalScore, withStmClock, type PracticalInput } from "./winprob";

export interface TaxedPosition {
  input: PracticalInput;
  /** Seconds. The mover's clock in the counterfactual — normally the game's start time. */
  referenceClock: number;
}

/** Difference between two forecasts with pace and prior decisions held fixed. */
export function positionClockTax(input: PracticalInput, referenceClock: number): number {
  const actual = practicalScore(input);
  const counterfactual = practicalScore(withStmClock(input, referenceClock));
  return counterfactual - actual;
}

function clockScore(input: PracticalInput) {
  if (hasOutcomes(ACTIVE_CURVE)) {
    const forecast = forecastOutcome(input, true, ACTIVE_CURVE);
    if (forecast) return forecast.score;
  }
  return practicalScore(input);
}

/** Compare a local change toward the starting clock, including increment surplus. */
export function clockComparison(input: PracticalInput, start: number) {
  const referenceClock = input.stmClock + Math.max(-10, Math.min(10, start - input.stmClock));
  const actualScore = clockScore(input);
  const referenceScore = clockScore(withStmClock(input, referenceClock));
  return { referenceClock, actualScore, referenceScore, effect: referenceScore - actualScore };
}

/** Raw sum for research diagnostics only. */
export function totalClockTax(positions: TaxedPosition[]): number {
  return positions.reduce((sum, p) => sum + positionClockTax(p.input, p.referenceClock), 0);
}
