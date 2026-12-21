import type { ParsedGame } from "./lichess/pgn";

/**
 * The replay parser carries the last known time across missing tags. If a
 * game has gaps, only a change proves that a new reading arrived. Keep a
 * gap open for that side until then, including across the opponent's move.
 * The engine still receives the original game.
 */
export function withDisplayClocks(game: ParsedGame): ParsedGame {
  if (game.clockTagged !== false || !game.positions.length) return game;

  let { whiteClock, blackClock } = game.positions[0];
  const positions = game.positions.map((position) => {
    const before = { whiteClock, blackClock };
    if (position.stmIsWhite) {
      whiteClock = position.whiteClockAfter === position.whiteClock
        ? null
        : position.whiteClockAfter;
    } else {
      blackClock = position.blackClockAfter === position.blackClock
        ? null
        : position.blackClockAfter;
    }
    return { ...position, ...before, whiteClockAfter: whiteClock, blackClockAfter: blackClock };
  });
  return { ...game, positions };
}
