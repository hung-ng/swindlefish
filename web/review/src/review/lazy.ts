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

export interface LazyReviewOptions {
  game: ParsedGame;
  playerIsWhite: boolean;
  analyser: Analyser;
  /** Ply index to expand outward from. Defaults to the start of the game. */
  from?: number;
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
  const { game, playerIsWhite, analyser, from = 0, onUpdate, shouldStop } = options;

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

  for (const index of analysisOrder(total, from)) {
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
