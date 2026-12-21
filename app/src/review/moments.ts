import { clockComparison } from "../model/clockTax";
import type { MoveClassification, MoveLabel } from "./classification";
import type { MoveFrame } from "./timeline";
import type { ReviewedGame } from "./verdict";

export type MomentPolarity = "positive" | "negative";

export interface ReviewMoment {
  ply: number;
  san: string;
  moverIsWhite: boolean;
  classification: MoveClassification;
  polarity: MomentPolarity;
  cost: number;
  clockEffect: number;
  threwNarrowWin: boolean;
  evidence: string;
}

const LABEL_PRIORITY: Partial<Record<MoveLabel, number>> = {
  brilliant: 100,
  great: 90,
  blunder: 80,
  mistake: 60,
};

function importance(moment: ReviewMoment): number {
  const label = LABEL_PRIORITY[moment.classification.label] ?? 0;
  const narrow = moment.threwNarrowWin ? 75 : 0;
  const clock = moment.clockEffect >= 0.1 ? 50 : 0;
  return Math.max(label, narrow, clock) + moment.cost;
}

function evidenceFor(frame: MoveFrame, clockEffect: number): string {
  if (frame.threwNarrowWin && frame.k !== null && frame.candidateCount !== null) {
    return `${frame.k} of ${frame.candidateCount} moves held the win`;
  }
  if (clockEffect >= 0.1) {
    const moverClock = frame.moverIsWhite
      ? frame.whiteClockBefore
      : frame.blackClockBefore;
    if (moverClock !== null) return `Played with ${Math.round(moverClock)}s`;
    return `${Math.round(clockEffect * 100)} practical points of clock sensitivity`;
  }
  if (frame.classification?.label === "great" && frame.k !== null && frame.candidateCount !== null) {
    return `${frame.k} of ${frame.candidateCount} moves held the position`;
  }
  if (frame.secondsSpent !== null) return `Found in ${frame.secondsSpent.toFixed(1)}s`;
  return frame.classification?.achievement
    ? "A scarce positive decision"
    : `${frame.classification?.pointsLost ?? 0} practical points lost`;
}

function replaceForMissingPolarity(
  selected: ReviewMoment[],
  available: ReviewMoment[],
  polarity: MomentPolarity,
): ReviewMoment[] {
  if (
    selected.some((moment) => moment.polarity === polarity) ||
    !available.some((moment) => moment.polarity === polarity)
  ) {
    return selected;
  }

  const replacement = available
    .filter((moment) => moment.polarity === polarity)
    .sort((a, b) => importance(b) - importance(a) || a.ply - b.ply)[0];
  const replaceAt = selected
    .map((moment, index) => ({ moment, index }))
    .filter(({ moment }) => moment.polarity !== polarity)
    .sort((a, b) => importance(a.moment) - importance(b.moment) || b.moment.ply - a.moment.ply)[0]
    ?.index;

  if (!replacement || replaceAt === undefined) return selected;
  return selected.map((moment, index) => index === replaceAt ? replacement : moment);
}

/**
 * Select the small set of reviewed-player decisions worth navigating directly.
 * Ranking is deterministic, but the returned cards are chronological so they
 * tell the game in the order it happened.
 */
export function selectMoments({
  game,
  frames,
}: {
  game: ReviewedGame | null;
  frames: MoveFrame[];
}): ReviewMoment[] {
  if (!game) return [];

  const positionByPly = new Map(
    game.positions
      .filter((position) => position.isReviewedPlayer)
      .map((position) => [position.ply, position]),
  );
  const clockEffects = new Map<number, number>();
  if (game.initialClock !== null) {
    for (const position of positionByPly.values()) {
      clockEffects.set(position.ply, clockComparison(position.input, game.initialClock).effect);
    }
  }
  const largestClockPly = [...clockEffects]
    .filter(([, effect]) => effect >= 0.1)
    .sort((a, b) => b[1] - a[1] || a[0] - b[0])[0]?.[0] ?? null;

  const candidates: ReviewMoment[] = [];
  for (const frame of frames) {
    if (!frame.isReviewedPlayer || !positionByPly.has(frame.ply) || !frame.classification) continue;
    const label = frame.classification.label;
    const positive = label === "brilliant" || label === "great";
    const negative = label === "mistake" || label === "blunder" || frame.threwNarrowWin;
    const clockEffect = clockEffects.get(frame.ply) ?? 0;
    const clockEligible = frame.ply === largestClockPly;
    if (!positive && !negative && !clockEligible) continue;

    candidates.push({
      ply: frame.ply,
      san: frame.san,
      moverIsWhite: frame.moverIsWhite,
      classification: frame.classification,
      polarity: positive ? "positive" : "negative",
      cost: frame.cost ?? frame.classification.pointsLost / 100,
      clockEffect,
      threwNarrowWin: frame.threwNarrowWin,
      evidence: evidenceFor(frame, clockEffect),
    });
  }

  const ranked = [...candidates].sort(
    (a, b) => importance(b) - importance(a) || a.ply - b.ply,
  );
  let selected = ranked.slice(0, 5);
  if (selected.length === 5) {
    selected = replaceForMissingPolarity(selected, ranked, "positive");
    selected = replaceForMissingPolarity(selected, ranked, "negative");
  }
  return selected.sort((a, b) => a.ply - b.ply);
}

export function momentMoveName(moment: Pick<ReviewMoment, "ply" | "san" | "moverIsWhite">): string {
  return `${Math.ceil(moment.ply / 2)}${moment.moverIsWhite ? "." : "..."}${moment.san}`;
}
