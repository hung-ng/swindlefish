import type { ParsedGame } from "../lichess/pgn";
import type { ReviewedGame } from "./verdict";

/**
 * Whether every reviewed-player ply has an honest grade.
 *
 * Per-ply rather than by count: the old gate compared the *number* of reviewed
 * positions with the number expected, so it would pass on the right number of
 * wrong plies (018 §5.3). Completion is defined over reviewed-player plies only —
 * opponent grades are context, and a missing one must not block Clock Tax.
 */
export function isReviewComplete(
  game: ParsedGame,
  reviewed: ReviewedGame | null,
  playerIsWhite: boolean,
): boolean {
  if (reviewed === null) return false;

  const graded = new Set(
    reviewed.positions
      .filter((position) => (
        position.isReviewedPlayer &&
        position.graded.k !== null &&
        position.classification !== null
      ))
      .map((position) => position.ply),
  );

  return game.positions
    .filter((position) => position.stmIsWhite === playerIsWhite)
    .every((position) => graded.has(position.ply));
}
