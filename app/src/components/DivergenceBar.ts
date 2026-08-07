/*
 * The pure readings behind the evaluation display.
 *
 * The `DivergenceBar` component this file was named for was retired with the
 * stacked report (018 §6); `EvaluationRail` shows both readings now. These
 * helpers are still the verified source of the engine reading and are kept
 * here, with their own tests, rather than duplicated into the new component.
 */
import type { GameEnding } from "../lichess/pgn";

/** The Lichess bar constant: the fixed, rating- and clock-blind reference. */
const LICHESS_K = 0.00368208;

/** The board has eight ranks, so the track has eight cells. */
export const CELLS = 8;

/** Expected score as the engine reading shows it: evaluation alone. */
export function engineBarScore(evalCp: number): number {
  return 1 / (1 + Math.exp(-LICHESS_K * evalCp));
}

/** A finished game's score: all of it, none of it, or halved. */
export const WON = 1;
export const LOST = 0;
export const EVEN = 0.5;

/**
 * The final reading for a game that is practically over, or null to keep the
 * evaluation.
 *
 * Checkmate and a fallen flag end the game whatever the position was worth a
 * move earlier, so the bar states the outcome instead of an evaluation. A
 * resignation returns null on purpose: the app reports "you resigned in a
 * position that was still playable", and a bar snapped to zero would contradict
 * the very verdict beneath it. `unknown` — an unfinished export — likewise keeps
 * whatever the engine last said.
 *
 * The score returned is the **reviewed player's**, matching the frame values it
 * substitutes for; the caller flips it for board orientation as usual.
 */
export function decidedScore(
  ending: GameEnding,
  result: string,
  playerIsWhite: boolean,
): number | null {
  if (
    ending === "stalemate" ||
    ending === "insufficient-material" ||
    ending === "repetition" ||
    ending === "fifty-move" ||
    ending === "agreement" ||
    ending === "draw"
  ) {
    return EVEN;
  }
  if (ending !== "checkmate" && ending !== "timeout") return null;

  // A decisive ending with a drawn or absent result token is contradictory;
  // "even" is the honest reading rather than inventing a winner.
  if (result !== "1-0" && result !== "0-1") return EVEN;
  const whiteWon = result === "1-0";
  return whiteWon === playerIsWhite ? WON : LOST;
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
