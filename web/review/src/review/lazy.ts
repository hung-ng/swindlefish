import type { Candidate } from "../engine/stockfish";
import type { ParsedGame } from "../lichess/pgn";
import { assembleReview, resultFor, type Analyser } from "./pipeline";
import type { ReviewedGame } from "./verdict";

/**
 * Order in which to analyse plies, nearest-first from a starting point.
 *
 * A search costs ~5s, so a 40-move game is minutes. Analysing front-to-back
 * means the position the user is looking at is the *last* thing computed. This
 * expands outward from where they are — index, index+1, index-1, index+2 — so
 * the visible move is graded within about two searches rather than two hundred
 * seconds.
 *
 * index+1 comes before index-1 deliberately: grading ply *i* needs the search at
 * *i+1*, since a move's cost is the change across it.
 */
export function analysisOrder(total: number, from: number): number[] {
  const order: number[] = [];
  const start = Math.min(Math.max(from, 0), Math.max(total - 1, 0));
  for (let radius = 0; radius <= total; radius += 1) {
    const forward = start + radius;
    if (radius === 0) {
      if (forward < total) order.push(forward);
      continue;
    }
    if (forward < total) order.push(forward);
    const backward = start - radius;
    if (backward >= 0) order.push(backward);
  }
  return order.slice(0, total);
}

/**
 * Analysis order that completes the reviewed player's moves soonest.
 *
 * Grading the player's move at ply *i* needs searches at both *i* and *i+1* —
 * the move's cost is the change across it, and *i+1* is the opponent's reply.
 * So the opponent's plies cannot simply be skipped; what can be changed is the
 * order they arrive in.
 *
 * Walking outward one ply at a time completes a player move only every *second*
 * search. Walking outward in (player ply, successor) pairs completes one per two
 * searches from the very first pair, which halves the time to each new grade on
 * a source like chess.com where nothing is pre-seeded. Total work is unchanged;
 * every index still appears exactly once.
 */
export function playerFirstOrder(
  total: number,
  from: number,
  isPlayerPly: (index: number) => boolean,
): number[] {
  const seen = new Set<number>();
  const order: number[] = [];
  const push = (index: number) => {
    if (index < 0 || index >= total || seen.has(index)) return;
    seen.add(index);
    order.push(index);
  };

  // Pairs first, expanding outward from the visible ply.
  for (const index of analysisOrder(total, from)) {
    if (!isPlayerPly(index)) continue;
    push(index);
    push(index + 1);
  }
  // Then whatever is left — trailing opponent plies that completed no pair.
  for (const index of analysisOrder(total, from)) push(index);

  return order;
}

export interface LazyReviewOptions {
  game: ParsedGame;
  playerIsWhite: boolean;
  analyser: Analyser;
  /** Ply index to expand outward from. Defaults to the start of the game. */
  from?: number;
  /**
   * Prioritise completing the player's own moves over a plain outward walk.
   * Worth setting when nothing is pre-seeded (chess.com ships no `%eval`), and
   * harmless when it is.
   */
  playerMovesFirst?: boolean;
  /** Called with a fresh review after every completed search. */
  onUpdate: (review: ReviewedGame, done: number, total: number) => void;
  /** Checked before each search; returning true stops the run. */
  shouldStop?: () => boolean;
}

/**
 * Analyse a game incrementally, reporting a usable review as it goes.
 *
 * Plan 013 §6: "analyse lazily (current position first, then prefetch)". The
 * whole-game `reviewGame` is still correct, but it blocks for minutes before
 * rendering anything; this exists so the interface can show real gradings
 * seconds after the user picks a game.
 *
 * Cancellation is cooperative via `shouldStop` rather than an AbortController:
 * the engine has no way to abandon a search in flight, so the honest granularity
 * is "between searches".
 */
export async function reviewGameLazily(options: LazyReviewOptions): Promise<ReviewedGame> {
  const {
    game,
    playerIsWhite,
    analyser,
    from = 0,
    playerMovesFirst = false,
    onUpdate,
    shouldStop,
  } = options;

  const analyses: Array<Candidate[] | null> = game.positions.map(() => null);
  const total = game.positions.length;
  const result = resultFor(game, playerIsWhite);
  let done = 0;

  // Emit once before searching anything. For a game Lichess has analysed this is
  // already the complete review, seeded from the PGN's own evals — waiting for
  // the first search would hide it for several seconds for no reason.
  onUpdate(
    {
      id: game.id,
      initialClock: game.initialClock,
      result,
      positions: assembleReview(game, playerIsWhite, analyses),
    },
    0,
    total,
  );

  const order = playerMovesFirst
    ? playerFirstOrder(total, from, (i) => game.positions[i].stmIsWhite === playerIsWhite)
    : analysisOrder(total, from);

  for (const index of order) {
    if (shouldStop?.()) break;
    analyses[index] = await analyser.analyse(game.positions[index].fen);
    done += 1;
    onUpdate(
      {
        id: game.id,
        initialClock: game.initialClock,
        result,
        positions: assembleReview(game, playerIsWhite, analyses),
      },
      done,
      total,
    );
  }

  return {
    id: game.id,
    initialClock: game.initialClock,
    result,
    positions: assembleReview(game, playerIsWhite, analyses),
  };
}
