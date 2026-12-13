import { isNarrow, WIN_THRESHOLD_CP } from "../engine/narrowness";
import { MATE_CP } from "../engine/uci";
import type { Candidate } from "../engine/stockfish";
import type { SearchPriority } from "../engine/priorityLeasePool";
import { incrementFrom, initialClockForSide, type ParsedGame } from "../lichess/pgn";
import { gradeMove } from "./grade";
import { BRILLIANT_ENABLED } from "./brilliantGate";
import { classifyMove } from "./classification";
import { ACTIVE_CURVE } from "../model/curve";
import { historyFeatures, type HistoryGame } from "../model/featuresV4";
import { baseSecondsFrom, MODEL_FALLBACK_RATING, toModelInput } from "./modelInput";
import type { ReviewedGame, ReviewedPosition } from "./verdict";

/**
 * The engine seam. `Engine` and `EnginePool` satisfy this; tests substitute a fake.
 *
 * `multipv` narrows the search when the caller only needs the position's best
 * eval rather than the whole candidate list. Optional so that a fake analyser
 * can ignore it entirely.
 */
export interface Analyser {
  analyse(
    fen: string,
    multipv?: number,
    priority?: SearchPriority,
  ): Promise<Candidate[]>;
}

function bestEval(candidates: Candidate[]): number {
  return candidates.length > 0 ? Math.max(...candidates.map((c) => c.evalCp)) : 0;
}

/**
 * Whether an eval scalar represents a forced mate.
 *
 * Both sources collapse mate to exactly +/-MATE_CP before it reaches here — the
 * engine in `uci.ts:parseInfoLine`, the PGN in `pgn.ts:parseEval` for `#` scores —
 * and a real search never returns exactly +/-10000 as a centipawn score. Verified
 * on the 4,000,017-row fitting corpus: `|eval| === 10000` and `is_mate` agree on
 * every row, in both directions.
 *
 * Derived here rather than threaded through `ParsedFrame` and `stateEval` because
 * the scalar already carries the information losslessly; adding a parallel field
 * would create two sources of truth that could disagree.
 */
function isMateEval(evalCp: number): boolean {
  return Math.abs(evalCp) === MATE_CP;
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
 * The evaluation at a board *state*, in that state's side-to-move view.
 *
 * State `i` is the position after move `i`, which is the position move `i`'s
 * `%eval` annotation describes (018 §7). State 0 is the initial position, which
 * no annotation covers.
 */
export function stateEval(game: ParsedGame, state: number): number | null {
  if (state === 0) return null;
  const frame = game.positions[state - 1];
  if (!frame || frame.lichessEvalCp === null) return null;
  // Lichess writes from White's point of view. The side to move at this state is
  // the *opposite* of the mover who produced it — using the mover's colour here
  // flips the sign on every reading.
  const whiteToMoveHere = !frame.stmIsWhite;
  return whiteToMoveHere ? frame.lichessEvalCp : -frame.lichessEvalCp;
}

/**
 * Build the reviewable positions from however much analysis exists.
 *
 * Pure and synchronous — it can run after every completed search without
 * touching the engine. A ply is only included once its *successor* has been
 * analysed too, because the move's cost is the change across it; until then the
 * position has no honest grade and is better absent than shown wrong.
 *
 * Every graded ply needs the state after it, including the game's last: the real
 * final position is searched like any other. Nothing is graded against a
 * fabricated successor (018 §7.1).
 *
 * Both players' moves are graded for cost and label; narrowness stays
 * reviewed-player-only, because only their plies are searched with a candidate
 * list. This costs no additional analysis time — the opponent's evaluations were
 * already computed as the "after" side of the reviewed player's moves, and were
 * previously discarded (018 §5.4).
 */
export function assembleReview(
  game: ParsedGame,
  playerIsWhite: boolean,
  analyses: Analyses,
): ReviewedPosition[] {
  const positions: ReviewedPosition[] = [];

  /**
   * Evaluation at state `index`, mover's point of view, preferring our own search
   * and falling back to the eval Lichess shipped in the PGN.
   *
   * Plan 013 §6: Lichess evals seed the bar instantly while WASM refines and adds
   * multipv/narrowness. Narrowness is never sourced from here — a single eval
   * cannot say how many moves held the win.
   */
  const evalAt = (index: number): number | null => {
    // A checkmated position has no legal moves, so Stockfish returns an empty
    // candidate list. `bestEval([])` is the neutral fallback used for ordinary
    // missing analysis, but it would turn the mating move into a fake score
    // loss. At the terminal state the game result is authoritative: the side
    // to move is mated, hence -MATE_CP in this side-to-move convention.
    if (index === game.positions.length && game.ending === "checkmate") {
      return -MATE_CP;
    }
    const searched = analyses[index];
    if (searched) return bestEval(searched);
    // `analyses[i]` is the search of `positions[i].fen`, the state *before* move
    // `i+1` — which is state `i`. `stateEval` is indexed by state, so the two
    // agree directly; the annotation it reads is the one on `positions[i - 1]`,
    // the move that produced this state.
    return stateEval(game, index);
  };

  // The v4 curve reads each position's history. Built only when v4 is active, so
  // the other curves pay nothing for it, and only for games like the ones it was
  // fitted on: a `%clk` tag on every move and a parseable TimeControl. The
  // increment is the header's, as in the fit, even for a berserked side. Ply 0
  // and every other game are scored with v3.4.
  const headerBase = baseSecondsFrom(game.timeControl);
  const headerIncrement = incrementFrom(game.timeControl ?? "");
  const historyGame: HistoryGame | null =
    ACTIVE_CURVE === "v4" &&
    game.clockTagged === true &&
    headerBase !== null &&
    headerIncrement !== null
      ? {
          positions: game.positions,
          evalAt,
          baseSeconds: headerBase,
          increment: headerIncrement,
          whiteRating: game.whiteRating ?? MODEL_FALLBACK_RATING,
          blackRating: game.blackRating ?? MODEL_FALLBACK_RATING,
        }
      : null;

  for (let i = 0; i < game.positions.length; i += 1) {
    const position = game.positions[i];
    const moverIsWhite = position.stmIsWhite;
    const isReviewedPlayer = moverIsWhite === playerIsWhite;

    const evalCp = evalAt(i);
    if (evalCp === null) continue;

    // The state this move produced. For the last ply of the game that is the real
    // final state — it is searched like any other, and graded against. The old
    // `-input.evalCp` fallback made every final move cost exactly zero (018 §7.1).
    const afterEval = evalAt(i + 1);
    if (afterEval === null) continue;

    // Mover-relative, so an opponent row reports what *they* had and gave up.
    const stmClock = moverIsWhite ? position.whiteClock : position.blackClock;
    const oppClock = moverIsWhite ? position.blackClock : position.whiteClock;

    // The adapter owns the fallbacks that `pgn.ts` used to bake in (018 §7.1),
    // including the existing `?? game.initialClock` precedence for a ply whose
    // clock the source never published.
    const input = toModelInput({
      evalCp,
      stmRating: moverIsWhite ? game.whiteRating : game.blackRating,
      oppRating: moverIsWhite ? game.blackRating : game.whiteRating,
      stmClock,
      oppClock,
      initialClock: game.initialClock,
      fen: position.fen,
      side: moverIsWhite ? "w" : "b",
      timeControl: game.timeControl,
      increment: game.increment,
    });
    if (historyGame !== null && i >= 1) input.history = historyFeatures(historyGame, i);

    // Only the reviewed player's plies are searched at MULTI_PV, so only they
    // have a candidate list — and so only they can carry k (018 §5.4). A seeded
    // position is graded but carries no k either.
    const candidates = isReviewedPlayer ? (analyses[i] ?? []) : [];
    const graded = gradeMove({
      before: input,
      afterEvalCp: afterEval,
      afterIsMate: isMateEval(afterEval),
      afterFen: position.fenAfter,
      candidates,
    });
    const candidateEvidence = analyses[i]
      ? isReviewedPlayer
        ? "full"
        : "best-only"
      : "pending";
    const classification = classifyMove({
      cost: graded.cost,
      scoreBefore: graded.scoreBefore,
      scoreAfter: graded.scoreAfter,
      playedUci: position.uci,
      beforeFen: position.fen,
      candidates: analyses[i],
      candidateEvidence,
      scope: isReviewedPlayer ? "reviewed-game" : "opponent-game",
      brilliantEnabled: BRILLIANT_ENABLED,
    });

    const wasNarrowWin = isNarrow(candidates);
    // Thrown = the position was a narrow win and the move gave the win away.
    // `-afterEval` converts the opponent's view back to the mover's.
    const stillWinning = -afterEval >= WIN_THRESHOLD_CP;
    const threwNarrowWin = wasNarrowWin && !stillWinning;

    positions.push({
      ply: position.ply,
      input,
      graded,
      classification,
      afterEvalCp: afterEval,
      moverIsWhite,
      isReviewedPlayer,
      wasNarrowWin,
      threwNarrowWin,
    });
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
  // States, not moves: the extra final entry is the position the last move
  // produced, which grading that move needs (018 §7).
  const stateFens = [
    ...game.positions.map((position) => position.fen),
    game.positions[game.positions.length - 1]?.fenAfter,
  ].filter((fen): fen is string => fen !== undefined);

  const analyses: Array<Candidate[] | null> = stateFens.map(() => null);
  for (let i = 0; i < stateFens.length; i += 1) {
    analyses[i] = await analyser.analyse(stateFens[i]);
    onProgress?.(i + 1, stateFens.length);
  }

  const positions = assembleReview(game, playerIsWhite, analyses);
  const result = resultFor(game, playerIsWhite);

  return {
    id: game.id,
    initialClock: initialClockForSide(game, playerIsWhite),
    result,
    positions,
  };
}
