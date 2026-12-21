import { clockComparison } from "../model/clockTax";
import type { ReviewedGame } from "./verdict";

export interface AccountReport {
  games: number;
  /** Mean local clock effect across games with timing data. */
  clockTax: number;
  /** Winning positions with k ≤ 3 where the win was lost. */
  thrownNarrowWins: number;
  worstGameId: string | null;
}

/** Each decision counts once, including those with no clock change. */
export function gameClockTax(game: ReviewedGame): number {
  const start = game.initialClock;
  if (start === null) return 0;
  const positions = game.positions.filter((p) => p.isReviewedPlayer);
  if (!positions.length) return 0;
  return (
    positions.reduce((sum, p) => sum + clockComparison(p.input, start).effect, 0) / positions.length
  );
}

export function accountReport(games: ReviewedGame[]): AccountReport {
  let clockTax = 0;
  let timed = 0;
  let thrownNarrowWins = 0;
  let worstGameId: string | null = null;
  let worstTax = -Infinity;

  for (const game of games) {
    thrownNarrowWins += game.positions.filter((p) => p.isReviewedPlayer && p.threwNarrowWin).length;
    if (game.initialClock === null || !game.positions.some((p) => p.isReviewedPlayer)) continue;
    timed++;
    const tax = gameClockTax(game);
    clockTax += tax;
    if (tax > worstTax) {
      worstTax = tax;
      worstGameId = game.id;
    }
  }

  return {
    games: games.length,
    clockTax: timed ? clockTax / timed : 0,
    thrownNarrowWins,
    worstGameId: games.length > 0 ? worstGameId : null,
  };
}
