import { positionClockTax } from "../model/clockTax";
import { practicalScore, withStmClock } from "../model/winprob";
import type { MoveLabel } from "./classification";
import {
  momentMoveName,
  selectMoments,
  type ReviewMoment,
} from "./moments";
import type { MoveFrame } from "./timeline";
import type { ReviewedGame } from "./verdict";

export interface GameArcPoint {
  ply: number;
  san: string;
  practical: number;
  engine: number;
  clockRatio: number | null;
  moment: ReviewMoment | null;
}

export interface GameClockSummary {
  averageEffect: number;
  cumulative: number;
  largestCost: {
    ply: number;
    san: string;
    moverIsWhite: boolean;
    effect: number;
    actualScore: number;
    referenceScore: number;
    actualClock: number;
  } | null;
}

export interface CompletedGameSummary {
  headline: string;
  detail: string;
  moments: ReviewMoment[];
  labelCounts: Record<MoveLabel, number>;
  arc: GameArcPoint[];
  clock: GameClockSummary | null;
}

const ALL_LABELS: MoveLabel[] = [
  "brilliant",
  "great",
  "best",
  "good",
  "inaccuracy",
  "mistake",
  "blunder",
];

function emptyLabelCounts(): Record<MoveLabel, number> {
  return Object.fromEntries(ALL_LABELS.map((label) => [label, 0])) as Record<MoveLabel, number>;
}

function isQualifyingMoveMoment(moment: ReviewMoment): boolean {
  return (
    moment.classification.label === "brilliant" ||
    moment.classification.label === "great" ||
    moment.classification.label === "mistake" ||
    moment.classification.label === "blunder" ||
    moment.threwNarrowWin
  );
}

function strongestPositive(moments: ReviewMoment[]): ReviewMoment | null {
  return moments
    .filter((moment) => moment.polarity === "positive")
    .sort((a, b) => {
      const labelDifference = Number(b.classification.label === "brilliant") - Number(a.classification.label === "brilliant");
      return labelDifference || a.ply - b.ply;
    })[0] ?? null;
}

function decisiveNegative(moments: ReviewMoment[]): ReviewMoment | null {
  return moments
    .filter((moment) => moment.polarity === "negative" && isQualifyingMoveMoment(moment))
    .sort((a, b) => b.cost - a.cost || a.ply - b.ply)[0] ?? null;
}

function story(args: {
  game: ReviewedGame;
  moments: ReviewMoment[];
  clock: GameClockSummary | null;
}): Pick<CompletedGameSummary, "headline" | "detail"> {
  const { game, moments, clock } = args;
  const positive = strongestPositive(moments);
  const negative = decisiveNegative(moments);

  if (positive && negative && positive.ply < negative.ply) {
    return {
      headline: "You fought back, then one move decided it.",
      detail:
        `${momentMoveName(positive)} was the strongest positive turn; ` +
        `${momentMoveName(negative)} gave up ${negative.classification.pointsLost} practical points.`,
    };
  }

  if (positive && negative && negative.ply < positive.ply && game.result !== "loss") {
    return {
      headline: "You recovered and found your way back.",
      detail:
        `${momentMoveName(negative)} gave up ${negative.classification.pointsLost} practical points, ` +
        `then ${momentMoveName(positive)} supplied the later positive turn.`,
    };
  }

  if (positive && (!negative || negative.ply < positive.ply) && game.result === "win") {
    return {
      headline: "You found the key moment and converted it.",
      detail: `${momentMoveName(positive)} was the game's strongest positive decision, with no later Mistake or Blunder.`,
    };
  }

  if (positive && (!negative || negative.ply < positive.ply)) {
    return {
      headline: "You found the game's strongest positive turn.",
      detail: `${momentMoveName(positive)} was the game's strongest positive decision, with no later Mistake or Blunder.`,
    };
  }

  const hasMoveMoment = moments.some(isQualifyingMoveMoment);
  if (!hasMoveMoment && clock?.largestCost && clock.largestCost.effect >= 0.1) {
    const largest = clock.largestCost;
    const frame = moments.find((moment) => moment.ply === largest.ply);
    const move = momentMoveName(frame ?? largest);
    return {
      headline: "The position stayed close, but time pressure changed its practical value.",
      detail:
        `${move} had the largest clock effect: ` +
        `${Math.round(largest.effect * 100)} practical points with ${Math.round(largest.actualClock)}s remaining.`,
    };
  }

  return {
    headline: "The game stayed within a narrow practical range.",
    detail: negative
      ? `${momentMoveName(negative)} was the largest recorded swing at ${negative.classification.pointsLost} practical points.`
      : "No reviewed-player decision met the turning-point thresholds.",
  };
}

/** Derive every completed-game surface from immutable reviewed facts. */
export function completedGameSummary({
  game,
  frames,
}: {
  game: ReviewedGame;
  frames: MoveFrame[];
}): CompletedGameSummary {
  const moments = selectMoments({ game, frames });
  const momentByPly = new Map(moments.map((moment) => [moment.ply, moment]));
  const labelCounts = emptyLabelCounts();
  for (const position of game.positions) {
    if (position.isReviewedPlayer && position.classification) {
      labelCounts[position.classification.label] += 1;
    }
  }

  const arc = frames.flatMap((frame): GameArcPoint[] => {
    if (frame.scoreAfter === null || frame.engineAfter === null) return [];
    const moverClock = frame.moverIsWhite
      ? frame.whiteClockBefore
      : frame.blackClockBefore;
    const clockRatio = game.initialClock === null || moverClock === null
      ? null
      : Math.max(0, Math.min(1, moverClock / game.initialClock));
    return [{
      ply: frame.ply,
      san: frame.san,
      practical: frame.scoreAfter,
      engine: frame.engineAfter,
      clockRatio,
      moment: momentByPly.get(frame.ply) ?? null,
    }];
  });

  const frameByPly = new Map(frames.map((frame) => [frame.ply, frame]));
  const playerPositions = game.positions.filter((position) => position.isReviewedPlayer);
  const clock: GameClockSummary | null = game.initialClock === null
    ? null
    : (() => {
        const effects = playerPositions.map((position) => {
          const actualScore = practicalScore(position.input);
          const referenceScore = practicalScore(
            withStmClock(position.input, game.initialClock!),
          );
          return {
            position,
            effect: positionClockTax(position.input, game.initialClock!),
            actualScore,
            referenceScore,
          };
        });
        const averageEffect = effects.length === 0
          ? 0
          : effects.reduce((sum, row) => sum + row.effect, 0) / effects.length;
        const largest = effects
          .filter((row) => row.effect > 0)
          .sort((a, b) => b.effect - a.effect || a.position.ply - b.position.ply)[0] ?? null;
        return {
          averageEffect,
          cumulative: effects.reduce((sum, row) => sum + row.effect, 0),
          largestCost: largest
            ? {
                ply: largest.position.ply,
                san: frameByPly.get(largest.position.ply)?.san ?? `move ${largest.position.ply}`,
                moverIsWhite: largest.position.moverIsWhite,
                effect: largest.effect,
                actualScore: largest.actualScore,
                referenceScore: largest.referenceScore,
                actualClock: largest.position.input.stmClock,
              }
            : null,
        };
      })();

  return {
    ...story({ game, moments, clock }),
    moments,
    labelCounts,
    arc,
    clock,
  };
}
