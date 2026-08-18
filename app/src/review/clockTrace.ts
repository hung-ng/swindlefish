import { initialClockForSide, type ParsedGame } from "../lichess/pgn";

export interface ClockTrace {
  /**
   * Seconds left on the reviewed player's clock after each of their own moves,
   * in order. The opponent's clock is not part of this — the trace describes one
   * player's time, the way Clock Tax does.
   */
  readings: number[];
  /** The lowest reading reached. Never null: an empty trace returns null whole. */
  low: number;
  /**
   * The clock the game started with, or null when the export carried no usable
   * TimeControl. The sparkline scales against this so a bullet game is not drawn
   * as a cliff beside a classical one — the same reference `gameClockTax` uses.
   */
  initialClock: number | null;
}

/**
 * What the reviewed player's clock did over the game.
 *
 * Purely descriptive: this reads the `%clk` tags and reports them. It grades
 * nothing, ranks nothing, and applies no threshold. The picker shows it so a
 * reader can see where their time went and judge for themselves; the only clock
 * *judgement* this product makes is Clock Tax, which is fitted, and which stays
 * behind a completed analysis.
 *
 * Returns null when the game carries no usable clock readings at all — daily and
 * correspondence games, and any export without `%clk`. That null is the single
 * place the "no trace" case is decided, so no caller has to invent a zero.
 */
export function clockTrace(
  game: ParsedGame,
  playerIsWhite: boolean,
): ClockTrace | null {
  const readings: number[] = [];

  for (const position of game.positions) {
    // The mover's own clock after their move: the reading the tag states.
    if (position.stmIsWhite !== playerIsWhite) continue;
    const after = playerIsWhite ? position.whiteClockAfter : position.blackClockAfter;
    if (after === null) continue;
    readings.push(after);
  }

  if (readings.length === 0) return null;

  return {
    readings,
    low: Math.min(...readings),
    initialClock: initialClockForSide(game, playerIsWhite),
  };
}

/** "4s" under a minute, "1:12" above it. The lowest point, stated plainly. */
export function formatLowClock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  if (whole < 60) return `${whole}s`;
  const minutes = Math.floor(whole / 60);
  return `${minutes}:${String(whole % 60).padStart(2, "0")}`;
}
