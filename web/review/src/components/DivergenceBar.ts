/*
 * The pure readings behind the evaluation display.
 *
 * The `DivergenceBar` component this file was named for was retired with the
 * stacked report (018 §6); `EvaluationRail` shows both readings now. These
 * helpers are still the verified source of the engine reading and are kept
 * here, with their own tests, rather than duplicated into the new component.
 */
/** The Lichess bar constant: the fixed, rating- and clock-blind reference. */
const LICHESS_K = 0.00368208;

/** The board has eight ranks, so the track has eight cells. */
export const CELLS = 8;

/** Expected score as the engine reading shows it: evaluation alone. */
export function engineBarScore(evalCp: number): number {
  return 1 / (1 + Math.exp(-LICHESS_K * evalCp));
}

function clampUnit(value: number): number {
  return Math.min(Math.max(value, 0), 1);
}

export function filledCells(score: number): number {
  return Math.round(clampUnit(score) * CELLS);
}

/** Below ten percentage points, the gap is not worth a sentence. */
const NOTABLE_GAP = 0.1;

export function disagreementNote(practical: number, engine: number): string | null {
  const gap = practical - engine;
  if (Math.abs(gap) < NOTABLE_GAP) return null;
  const points = Math.round(Math.abs(gap) * 100);
  const direction = gap > 0 ? "better" : "worse";
  return `For these two players on these clocks, ${points} points ${direction} than the engine reads it.`;
}
