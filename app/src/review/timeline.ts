import type { Outcome } from "../model/forecastV5";
import { decidedScore, engineBarScore } from "../components/DivergenceBar";
import type { ParsedGame } from "../lichess/pgn";
import type { MoveClassification } from "./classification";
import type { ReviewedGame, ReviewedPosition } from "./verdict";

/**
 * Why a frame carries no `k`.
 *
 * Plan 018 §7 requires these be distinguishable rather than inferred from a null:
 * an opponent move will *never* carry narrowness, which is a permanent product
 * decision, and rendering that as "pending" would promise analysis that is never
 * coming.
 */
export type NarrownessState = "known" | "pending" | "unavailable" | "inapplicable";

export interface MoveFrame {
  ply: number;
  san: string;
  uci: string;
  moverIsWhite: boolean;
  isReviewedPlayer: boolean;
  fenBefore: string;
  fenAfter: string;
  whiteClockBefore: number | null;
  blackClockBefore: number | null;
  whiteClockAfter: number | null;
  blackClockAfter: number | null;
  /**
   * Seconds the mover spent on this move: `before - after + increment`.
   *
   * Null when either clock reading or the increment is unknown — the figure
   * is genuinely uncomputable then, and 018 §4.2 forbids substituting a
   * fallback. Clamped at zero because clock tags round.
   */
  secondsSpent: number | null;
  /**
   * Practical score, always from the **reviewed player's** perspective — including
   * on opponent moves, where a costly move by them raises this number.
   */
  scoreBefore: number | null;
  scoreAfter: number | null;
  /** Reviewed player's chances after the move. The flag risk belongs to the next mover. */
  outcome?: Outcome;
  mistakeRisk?: number;
  likelyMoves?: ReviewedPosition["likelyMoves"];
  /**
   * Engine expected score, same before/after pair and the same reviewed-player
   * perspective as `scoreBefore`/`scoreAfter`, so the two methods can be read
   * against each other without either side re-normalizing.
   */
  engineBefore: number | null;
  engineAfter: number | null;
  /**
   * Expected points the **mover** gave up. Stated from their point of view, which
   * is the opposite convention to `scoreBefore`/`scoreAfter` on opponent rows.
   * Plan 018 §7 names mixing the two as the likeliest defect here.
   */
  cost: number | null;
  classification: MoveClassification | null;
  k: number | null;
  candidateCount: number | null;
  narrowness: NarrownessState;
  narrowNote: string | null;
  /**
   * Whether the position was a *narrow win*: winning, with few moves holding it.
   *
   * `k` alone cannot say this. `countWinPreserving` returns 0 in any quiet
   * position — nothing is above the hold threshold because nothing is winning —
   * so a component testing `k <= NARROW_MAX_K` would badge every ordinary
   * opening move "narrow 0/20". The badge belongs to this flag, which carries
   * `isNarrow`'s winning-position requirement with it.
   */
  wasNarrowWin: boolean;
  threwNarrowWin: boolean;
}

/**
 * One display-ready timeline: every ply of the game, with review data attached
 * where it exists.
 *
 * The interface consumes this and nothing else, so components never merge PGN and
 * review data themselves (018 §6). Rows exist as soon as the PGN parses and never
 * reorder as grades arrive, which is what keeps the workspace from resizing
 * during a four-minute analysis.
 */
export function buildTimeline(args: {
  game: ParsedGame;
  playerIsWhite: boolean;
  reviewed: ReviewedGame | null;
}): MoveFrame[] {
  const { game, playerIsWhite, reviewed } = args;
  const byPly = new Map(reviewed?.positions.map((p) => [p.ply, p]) ?? []);

  // The decided outcome belongs to the final ply and lives here rather than in
  // a component, because more than one consumer reads it: the evaluation rail
  // and the completed-game arc both render the last frame, and when only the rail
  // substituted, a checkmate showed as decided beside a bar still reading the
  // pre-mate probability.
  //
  // decidedScore returns null for a resignation on purpose — the evaluation it
  // was given up at is the evidence behind the "still playable" verdict.
  const lastPly = game.positions[game.positions.length - 1]?.ply ?? null;
  const decided = decidedScore(game.ending, game.result, playerIsWhite);

  return game.positions.map((position) => {
    const isReviewedPlayer = position.stmIsWhite === playerIsWhite;
    const graded = byPly.get(position.ply) ?? null;

    // The model states scores from the mover's point of view. The workspace
    // states them from the reviewed player's, always — so an opponent row is
    // flipped, and only the score is flipped, never the cost.
    const asReviewed = (score: number): number =>
      isReviewedPlayer ? score : 1 - score;

    const scoreBefore = graded
      ? asReviewed(graded.beforeForecast?.score ?? graded.graded.scoreBefore)
      : null;
    const after = graded?.afterForecast;
    const scoreAfter = graded
      ? asReviewed(after ? 1 - after.score : graded.graded.scoreAfter)
      : null;
    const next = after?.outcome;
    const outcome = next && isReviewedPlayer
      ? { ...next, win: next.loss, loss: next.win }
      : next;

    // `afterEvalCp` is the search of the position the move produced, so it is
    // stated from the *opponent's* side; negating brings it back to the mover's,
    // which is the view `asReviewed` expects. Holding +400 reads as -400 there.
    const engineBefore = graded ? asReviewed(engineBarScore(graded.input.evalCp)) : null;
    const engineAfter = graded
      ? asReviewed(engineBarScore(-graded.afterEvalCp))
      : null;

    const isFinalPly = position.ply === lastPly;

    // Both readings are replaced together: they describe the same finished
    // position, and leaving the engine bar on an evaluation beside a decided
    // practical bar would show a disagreement the game no longer has.
    const finalScoreAfter = isFinalPly && decided !== null ? decided : scoreAfter;
    const finalEngineAfter = isFinalPly && decided !== null ? decided : engineAfter;

    // Time spent is the mover's own clock delta plus the increment they were
    // credited for completing the move.
    const clockBefore = position.stmIsWhite ? position.whiteClock : position.blackClock;
    const clockAfter = position.stmIsWhite
      ? position.whiteClockAfter
      : position.blackClockAfter;
    const secondsSpent =
      clockBefore === null ||
      clockAfter === null ||
      typeof game.increment !== "number"
        ? null
        : Math.max(0, clockBefore - clockAfter + game.increment);

    const narrowness: NarrownessState = !isReviewedPlayer
      ? "inapplicable"
      : graded === null || graded.graded.k === null
        ? "pending"
        : "known";

    return {
      ply: position.ply,
      san: position.san,
      uci: position.uci,
      moverIsWhite: position.stmIsWhite,
      isReviewedPlayer,
      fenBefore: position.fen,
      fenAfter: position.fenAfter,
      whiteClockBefore: position.whiteClock,
      blackClockBefore: position.blackClock,
      whiteClockAfter: position.whiteClockAfter,
      blackClockAfter: position.blackClockAfter,
      secondsSpent,
      scoreBefore,
      scoreAfter: finalScoreAfter,
      ...(outcome && !(isFinalPly && decided !== null) ? { outcome } : {}),
      engineBefore,
      engineAfter: finalEngineAfter,
      cost: graded?.graded.cost ?? null,
      ...(graded?.mistakeRisk !== undefined ? { mistakeRisk: graded.mistakeRisk } : {}),
      ...(graded?.likelyMoves && { likelyMoves: graded.likelyMoves }),
      classification: graded?.classification ?? null,
      k: graded?.graded.k ?? null,
      candidateCount: graded?.graded.candidateCount ?? null,
      narrowness,
      narrowNote: graded?.graded.narrowNote ?? null,
      wasNarrowWin: graded?.wasNarrowWin ?? false,
      threwNarrowWin: graded?.threwNarrowWin ?? false,
    };
  });
}
