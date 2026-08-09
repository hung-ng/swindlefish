import { countWinPreserving, isNarrow } from "../engine/narrowness";
import type { Candidate } from "../engine/stockfish";
import { practicalScore, type PracticalInput } from "../model/winprob";

/**
 * Three tiers, in expected points. Deliberately not the blunder taxonomy: the
 * point is to be kinder *and* more honest than "blunder", which charges the same
 * word to a drop that lost the game and a drop that lost a won game's polish.
 */
export type MoveLabel = "cheap" | "costly" | "decisive";

export const COSTLY_THRESHOLD = 0.1;
export const DECISIVE_THRESHOLD = 0.25;

export interface GradedMove {
  /** Expected points given up, in [0, 1]. */
  cost: number;
  /**
   * The two curve readings the cost came from, mover-relative.
   *
   * Returned rather than left to callers to reconstruct as `scoreBefore - cost`.
   * That subtraction is lossy in both directions: `cost` is floored at zero, so a
   * move that *raises* the score — including one whose capture triggers the
   * rules-derived material bound (ADR 021) — reconstructs back to the pre-move
   * number. The after-score is also the only place the post-move board's bound
   * is known, since `before.fen` describes the position the move left.
   */
  scoreBefore: number;
  scoreAfter: number;
  label: MoveLabel;
  /** Win-preserving candidate count, or null when the position was not searched. */
  k: number | null;
  /**
   * How many candidates the engine actually returned. Usually MULTI_PV, but
   * fewer when the position has fewer legal moves — so "k of N" stays truthful
   * instead of always claiming "of 20".
   */
  candidateCount: number;
  /** Set only when a costly move happened in a narrow position. */
  narrowNote: string | null;
}

function labelFor(cost: number): MoveLabel {
  if (cost >= DECISIVE_THRESHOLD) return "decisive";
  if (cost >= COSTLY_THRESHOLD) return "costly";
  return "cheap";
}

/**
 * Grade one move by what it cost in practical terms.
 *
 * Cost is the drop in expected score across the move, with clocks and ratings
 * held at their pre-move values — so this measures the move, not the clock. The
 * clock's own contribution is a separate quantity (`clockTax`), and keeping them
 * separate is what stops the report double-counting.
 *
 * `afterEvalCp` is the search of the position *after* the move, so it is stated
 * from the opponent's point of view and is negated to bring it back to the
 * mover's. Holding a +400 advantage means an after-eval of -400.
 */
export function gradeMove(args: {
  before: PracticalInput;
  /** Engine eval after the move, side-to-move view (i.e. the opponent's). */
  afterEvalCp: number;
  /**
   * Whether the after-position is a forced mate. Negating the eval flips whose
   * mate it is but not *whether* it is one, so this passes through unnegated.
   */
  afterIsMate?: boolean;
  /** Board after the move; material can change across captures and promotions. */
  afterFen?: string;
  candidates: Candidate[];
}): GradedMove {
  const { before, afterEvalCp, afterIsMate = false, afterFen, candidates } = args;

  const scoreBefore = practicalScore(before);
  const scoreAfter = practicalScore({
    ...before,
    evalCp: -afterEvalCp,
    isMate: afterIsMate,
    ...(afterFen === undefined ? {} : { fen: afterFen }),
  });
  const cost = Math.max(0, scoreBefore - scoreAfter);
  const label = labelFor(cost);

  const k = candidates.length > 0 ? countWinPreserving(candidates) : null;
  const narrowNote =
    label !== "cheap" && isNarrow(candidates)
      ? `narrow: ${k} of ${candidates.length} moves held the win here`
      : null;

  return {
    cost,
    scoreBefore,
    scoreAfter,
    label,
    k,
    candidateCount: candidates.length,
    narrowNote,
  };
}
