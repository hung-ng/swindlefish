import { practicalScore } from "@swindlefish/shared";
import { engineBarScore } from "../components/DivergenceBar";
import type { ParsedGame } from "../lichess/pgn";
import type { MoveLabel } from "./grade";
import type { ReviewedGame } from "./verdict";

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
   * Practical score, always from the **reviewed player's** perspective — including
   * on opponent moves, where a costly move by them raises this number.
   */
  scoreBefore: number | null;
  scoreAfter: number | null;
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
  label: MoveLabel | null;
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

  return game.positions.map((position) => {
    const isReviewedPlayer = position.stmIsWhite === playerIsWhite;
    const graded = byPly.get(position.ply) ?? null;

    // The model states scores from the mover's point of view. The workspace
    // states them from the reviewed player's, always — so an opponent row is
    // flipped, and only the score is flipped, never the cost.
    const asReviewed = (score: number): number =>
      isReviewedPlayer ? score : 1 - score;

    const scoreBefore = graded ? asReviewed(practicalScore(graded.input)) : null;
    const scoreAfter = graded
      ? asReviewed(practicalScore(graded.input) - graded.graded.cost)
      : null;

    // `afterEvalCp` is the search of the position the move produced, so it is
    // stated from the *opponent's* side; negating brings it back to the mover's,
    // which is the view `asReviewed` expects. Holding +400 reads as -400 there.
    const engineBefore = graded ? asReviewed(engineBarScore(graded.input.evalCp)) : null;
    const engineAfter = graded
      ? asReviewed(engineBarScore(-graded.afterEvalCp))
      : null;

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
      scoreBefore,
      scoreAfter,
      engineBefore,
      engineAfter,
      cost: graded?.graded.cost ?? null,
      label: graded?.graded.label ?? null,
      k: graded?.graded.k ?? null,
      candidateCount: graded?.graded.candidateCount ?? null,
      narrowness,
      narrowNote: graded?.graded.narrowNote ?? null,
      wasNarrowWin: graded?.wasNarrowWin ?? false,
      threwNarrowWin: graded?.threwNarrowWin ?? false,
    };
  });
}
