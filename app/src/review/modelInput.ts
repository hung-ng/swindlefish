import { MATE_CP } from "../engine/uci";
import type { Side } from "../model/matingMaterial";
import type { PracticalInput } from "../model/winprob";

/**
 * The values the fitted curve is evaluated with when the source told us nothing.
 *
 * These used to live in `pgn.ts`, which made a game with no Elo header
 * indistinguishable downstream from a real 1500 game (plan 018 §7.1). The parser
 * now emits null and the substitution happens here, at the model boundary — so
 * calculation still has numbers to work with while the view can say "Unknown".
 */
export const MODEL_FALLBACK_RATING = 1500;
export const MODEL_FALLBACK_CLOCK = 180;

export interface SourceInput {
  evalCp: number;
  stmRating: number | null;
  oppRating: number | null;
  stmClock: number | null;
  oppClock: number | null;
  /** The game's own starting clock, preferred over the flat fallback. */
  initialClock: number | null;
  /** Present together in production so the rules-derived material bound can fire. */
  fen?: string;
  side?: Side;
  /**
   * The game's TimeControl header and increment, for the v3.4 curve's time-control
   * features (Plan 001). Omitted, the input carries no time control at all, which
   * the v2 curve never reads.
   */
  timeControl?: string | null;
  increment?: number | null;
}

/**
 * The base time from a TimeControl header: "180+2" -> 180, "0+1" -> 0.
 *
 * Unlike `pgn.ts`'s starting clock, base 0 is valid here when an increment
 * follows, because the model reads the base only through `max(base, 15)`. A bare
 * "0", a daily "1/259200" or an absent header is unknown.
 */
export function baseSecondsFrom(timeControl: string | null | undefined): number | null {
  if (!timeControl) return null;
  const parts = timeControl.split("+");
  if (parts.length > 2) return null;
  const base = Number(parts[0]);
  if (!Number.isFinite(base) || base < 0) return null;
  if (base === 0 && parts.length === 1) return null;
  return base;
}

/**
 * Fill unknown source values with the model's fallbacks, field by field.
 *
 * Clocks fall back to the game's own starting time before the flat 180s — the
 * precedence `pipeline.ts` already had as `stmClock ?? game.initialClock`. A
 * bullet game with one missing tag must not be scored as if it were 3+0.
 */
export function toModelInput(source: SourceInput): PracticalInput {
  const clockFallback = source.initialClock ?? MODEL_FALLBACK_CLOCK;
  return {
    evalCp: source.evalCp,
    stmRating: source.stmRating ?? MODEL_FALLBACK_RATING,
    oppRating: source.oppRating ?? MODEL_FALLBACK_RATING,
    stmClock: source.stmClock ?? clockFallback,
    oppClock: source.oppClock ?? clockFallback,
    // Both sources collapse a forced mate to exactly +/-10000 before it reaches
    // here (the engine in `uci.ts`, the PGN's `#` scores in `pgn.ts`), and no
    // centipawn score ever lands on that value. Deriving it in the one place that
    // builds a model input means every caller carries the flag (ADR 018).
    isMate: Math.abs(source.evalCp) === MATE_CP,
    ...(source.fen !== undefined && source.side !== undefined
      ? { fen: source.fen, side: source.side }
      : {}),
    // An unknown header falls back to the game's own starting clock, like the
    // clocks above, and an unknown increment to none.
    ...(source.timeControl !== undefined || source.increment !== undefined
      ? {
          baseSeconds: baseSecondsFrom(source.timeControl) ?? clockFallback,
          increment: source.increment ?? 0,
        }
      : {}),
  };
}

/** Build a model input for either colour while keeping frozen scratch clocks. */
export function scratchModelInput(args: {
  fen: string;
  evalCp: number;
  sideToMove: "w" | "b";
  whiteRating: number | null;
  blackRating: number | null;
  whiteClock: number | null;
  blackClock: number | null;
  initialClock: number | null;
  timeControl?: string | null;
  increment?: number | null;
}): PracticalInput {
  const white = args.sideToMove === "w";
  return toModelInput({
    evalCp: args.evalCp,
    stmRating: white ? args.whiteRating : args.blackRating,
    oppRating: white ? args.blackRating : args.whiteRating,
    stmClock: white ? args.whiteClock : args.blackClock,
    oppClock: white ? args.blackClock : args.whiteClock,
    initialClock: args.initialClock,
    fen: args.fen,
    side: args.sideToMove,
    ...(args.timeControl !== undefined || args.increment !== undefined
      ? { timeControl: args.timeControl, increment: args.increment }
      : {}),
  });
}
