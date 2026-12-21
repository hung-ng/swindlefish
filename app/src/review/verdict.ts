import type { HumanPrediction } from "../model/human";
import type { Outcome } from "../model/forecastV5";
import { practicalScore, type PracticalInput } from "../model/winprob";
import type { GradedMove } from "./grade";
import type { MoveClassification } from "./classification";

export interface ReviewedPosition {
  ply: number;
  input: PracticalInput;
  graded: GradedMove;
  classification: MoveClassification | null;
  /**
   * Engine eval of the position this move *produced*, in the side-to-move view
   * — so it is the opponent's, and negating brings it back to the mover's.
   *
   * `input.evalCp` is the state *before* the move. The workspace shows the board
   * after it, so the rail needs this to describe the state the viewer is
   * actually looking at rather than the previous one.
   */
  afterEvalCp: number;
  /** Estimated before observing the move, for its mover. */
  mistakeRisk?: number;
  likelyMoves?: HumanPrediction["moves"];
  /** Board readings and outcomes belong to the side about to move in each state. */
  beforeForecast?: { score: number; outcome?: Outcome };
  afterForecast?: { score: number; outcome?: Outcome };
  /** Which colour played this move. */
  moverIsWhite: boolean;
  /**
   * Whether this is the reviewed player's own move. Opponent rows are context
   * (018 §1) — whole-game reporting filters on this so Clock Tax and verdicts stay
   * one player's, not a symmetric report card.
   */
  isReviewedPlayer: boolean;
  wasNarrowWin: boolean;
  threwNarrowWin: boolean;
}

export interface ReviewedGame {
  id: string;
  /**
   * Seconds on the reviewed player's clock at move one — the Clock Tax
   * reference, including a Lichess berserk. Null when the source published no
   * usable TimeControl (018 §7.1); `gameClockTax` reports zero rather than
   * taxing against an invented reference.
   */
  initialClock: number | null;
  result: "win" | "loss" | "draw";
  positions: ReviewedPosition[];
}

/** A loss from above this practical score is worth remarking on. */
const PLAYABLE_ON_RESIGNATION = 0.2;

/** Eval staying inside ±1 pawn is what "the position was fine" means. */
const LEVEL_EVAL_CP = 100;

/** A practical-score fall this large, at level eval, is the clock's doing. */
const CLOCK_DECIDED_DROP = 0.25;

function percent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

/**
 * Plain-language findings for one game, from the practical-score trajectory.
 *
 * These are observations about what the position was worth, never advice about
 * what to play — the line ADR 017 draws and plan 013 §4 keeps.
 */
export function gameVerdicts(game: ReviewedGame): string[] {
  // Reviewed-player rows only: the verdicts are about this player's game, and
  // reading the opponent's practical scores into the same trajectory would
  // interleave two different perspectives (018 §5.4).
  const positions = game.positions.filter((p) => p.isReviewedPlayer);
  if (positions.length === 0) return [];

  const verdicts: string[] = [];
  const scores = positions.map((p) => practicalScore(p.input));

  const finalScore = scores[scores.length - 1];
  if (game.result === "loss" && finalScore >= PLAYABLE_ON_RESIGNATION) {
    verdicts.push(`You resigned a ${percent(finalScore)} position.`);
  }

  const evalsLevel = positions.every((p) => Math.abs(p.input.evalCp) <= LEVEL_EVAL_CP);
  const peak = Math.max(...scores);
  const trough = scores[scores.length - 1];
  if (evalsLevel && peak - trough >= CLOCK_DECIDED_DROP) {
    verdicts.push(
      `This game was decided on the clock: the evaluation never left ±1, ` +
        `but your practical score fell from ${percent(peak)} to ${percent(trough)} ` +
        `as your clock ran down.`,
    );
  }

  const thrown = positions.filter((p) => p.threwNarrowWin).length;
  if (thrown > 0) {
    verdicts.push(
      `${thrown} winning position${thrown === 1 ? "" : "s"} here had three or fewer ` +
        `moves that held the win.`,
    );
  }

  return verdicts;
}
