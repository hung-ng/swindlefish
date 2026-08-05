import { isNarrow, WIN_THRESHOLD_CP } from "../engine/narrowness";
import type { Candidate } from "../engine/stockfish";
import type { ParsedGame } from "../lichess/pgn";
import { gradeMove } from "./grade";
import { toModelInput } from "./modelInput";
import type { ReviewedGame, ReviewedPosition } from "./verdict";

/**
 * The engine seam. `Engine` and `EnginePool` satisfy this; tests substitute a fake.
 *
 * `multipv` narrows the search when the caller only needs the position's best
 * eval rather than the whole candidate list. Optional so that a fake analyser
 * can ignore it entirely.
 */
export interface Analyser {
  analyse(fen: string, multipv?: number): Promise<Candidate[]>;
}

function bestEval(candidates: Candidate[]): number {
  return candidates.length > 0 ? Math.max(...candidates.map((c) => c.evalCp)) : 0;
}

/**
 * Review one game from one player's side.
 *
 * Both players are modelled as human — the deliberate reversal of
 * `scoring.py`'s self-model, which assumed *we* play the engine's move. That
 * assumption was right for a swindle tool and is wrong for a review product
 * (plan 013 §2).
 *
 * Positions are analysed in order, one search at a time. The engine wrapper
 * queues internally, so awaiting sequentially costs nothing extra and keeps the
 * eval of position i+1 available as the "after" eval for move i.
 *
 * This whole-game path stays serial on purpose; `reviewGameLazily` is the one
 * the product drives, and the one that spreads searches across an `EnginePool`.
 */
/**
 * A search result per ply, or null where the engine has not reached yet.
 *
 * Sparse rather than dense because analysis arrives over minutes: the review is
 * assembled repeatedly from whatever is known so far.
 */
export type Analyses = ReadonlyArray<Candidate[] | null>;

/**
 * Build the reviewable positions from however much analysis exists.
 *
 * Pure and synchronous — it can run after every completed search without
 * touching the engine. A ply is only included once its *successor* has been
 * analysed too, because the move's cost is the change across it; until then the
 * position has no honest grade and is better absent than shown wrong.
 *
 * The exception is the game's final ply, which has no successor by definition
 * and is graded against its own evaluation.
 */
export function assembleReview(
  game: ParsedGame,
  playerIsWhite: boolean,
  analyses: Analyses,
): ReviewedPosition[] {
  const positions: ReviewedPosition[] = [];

  /**
   * Evaluation for a ply from the mover's point of view, preferring our own
   * search and falling back to the eval Lichess shipped in the PGN.
   *
   * Plan 013 §6: Lichess evals "seed the bar instantly while WASM refines and
   * adds multipv/narrowness". Most rated games carry `%eval` on every ply, so
   * this is what makes the bar meaningful before a four-minute analysis
   * finishes. The engine still supersedes it — and narrowness is never sourced
   * from here, because a single eval cannot say how many moves held the win.
   */
  const evalAt = (index: number): number | null => {
    const searched = analyses[index];
    if (searched) return bestEval(searched);
    const parsed = game.positions[index]?.lichessEvalCp;
    if (parsed === null || parsed === undefined) return null;
    // Lichess writes evals from White's point of view; the model wants the
    // side to move.
    return game.positions[index].stmIsWhite ? parsed : -parsed;
  };

  for (let i = 0; i < game.positions.length; i += 1) {
    const position = game.positions[i];
    if (position.stmIsWhite !== playerIsWhite) continue;

    const evalCp = evalAt(i);
    if (evalCp === null) continue;

    const isLastPly = i === game.positions.length - 1;
    const afterEval = evalAt(i + 1);
    if (afterEval === null && !isLastPly) continue;

    const stmClock = playerIsWhite ? position.whiteClock : position.blackClock;
    const oppClock = playerIsWhite ? position.blackClock : position.whiteClock;

    // The adapter owns the fallbacks that `pgn.ts` used to bake in (018 §7.1),
    // including the existing `?? game.initialClock` precedence for a ply whose
    // clock the source never published.
    const input = toModelInput({
      evalCp,
      stmRating: playerIsWhite ? game.whiteRating : game.blackRating,
      oppRating: playerIsWhite ? game.blackRating : game.whiteRating,
      stmClock,
      oppClock,
      initialClock: game.initialClock,
    });

    // The next position's evaluation is the opponent's view after our move.
    const afterEvalCp = afterEval ?? -input.evalCp;

    // Narrowness needs the candidate list, so it stays absent until this ply is
    // actually searched. A seeded position is graded but carries no k.
    const candidates = analyses[i] ?? [];
    const graded = gradeMove({ before: input, afterEvalCp, candidates });

    const wasNarrowWin = isNarrow(candidates);
    // Thrown = the position was a narrow win and the move gave the win away.
    // `-afterEvalCp` converts the opponent's view back to the mover's.
    const stillWinning = -afterEvalCp >= WIN_THRESHOLD_CP;
    const threwNarrowWin = wasNarrowWin && !stillWinning;

    positions.push({ ply: position.ply, input, graded, wasNarrowWin, threwNarrowWin });
  }

  return positions;
}

/** Which side's result this is, from the PGN result token. */
export function resultFor(game: ParsedGame, playerIsWhite: boolean): ReviewedGame["result"] {
  const playerWon = playerIsWhite ? game.result === "1-0" : game.result === "0-1";
  const playerLost = playerIsWhite ? game.result === "0-1" : game.result === "1-0";
  return playerWon ? "win" : playerLost ? "loss" : "draw";
}

export async function reviewGame(
  game: ParsedGame,
  playerIsWhite: boolean,
  analyser: Analyser,
  /**
   * Called after each position is searched. Searches cost seconds each, so a
   * full game is minutes — without this the UI has nothing to show but a
   * spinner.
   */
  onProgress?: (done: number, total: number) => void,
): Promise<ReviewedGame> {
  const analyses: Array<Candidate[] | null> = game.positions.map(() => null);
  for (let i = 0; i < game.positions.length; i += 1) {
    analyses[i] = await analyser.analyse(game.positions[i].fen);
    onProgress?.(i + 1, game.positions.length);
  }

  const positions = assembleReview(game, playerIsWhite, analyses);
  const result = resultFor(game, playerIsWhite);

  return { id: game.id, initialClock: game.initialClock, result, positions };
}
