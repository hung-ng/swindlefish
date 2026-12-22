import type { GameEnding } from "../lichess/pgn";

/** The Lichess bar constant: the fixed, rating- and clock-blind reference. */
const LICHESS_K = 0.00368208;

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
