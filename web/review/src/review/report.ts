import { positionClockTax } from "../model/clockTax";
import type { ReviewedGame } from "./verdict";

export interface AccountReport {
  games: number;
  /** Expected points lost to the clock. The headline. */
  clockTax: number;
  /** Winning positions with k ≤ 3 where the win was lost. */
  thrownNarrowWins: number;
  worstGameId: string | null;
}

/**
 * Clock Tax for one game, against its own starting clock.
 *
 * A game with no known starting clock has no honest reference to tax against, so
 * it contributes zero rather than being measured against a fabricated 180s.
 */
export function gameClockTax(game: ReviewedGame): number {
  if (game.initialClock === null) return 0;
  const reference = game.initialClock;
  return game.positions.reduce(
    (sum, p) => sum + positionClockTax(p.input, reference),
    0,
  );
}

/**
 * Roll up a set of reviewed games.
 *
 * Two numbers, because the product has two axes and only one of them is inside
 * the fitted curve. Clock Tax reads the model's clock terms; thrown narrow wins
 * counts what the model cannot see at all (plan 013 §5 keeps k out of the
 * probability in v1). Reporting them separately is the honest presentation of
 * that split — a single blended number would imply a model that does not exist.
 *
 * The reference clock is each game's own starting time, so a bullet game is not
 * taxed merely for being bullet — only for time the player actually lost.
 */
export function accountReport(games: ReviewedGame[]): AccountReport {
  let clockTax = 0;
  let thrownNarrowWins = 0;
  let worstGameId: string | null = null;
  let worstTax = -Infinity;

  for (const game of games) {
    const tax = gameClockTax(game);
    clockTax += tax;
    thrownNarrowWins += game.positions.filter((p) => p.threwNarrowWin).length;
    if (tax > worstTax) {
      worstTax = tax;
      worstGameId = game.id;
    }
  }

  return {
    games: games.length,
    clockTax,
    thrownNarrowWins,
    worstGameId: games.length > 0 ? worstGameId : null,
  };
}
