import { LABEL_COPY, type MoveLabel } from "../review/classification";
import type { MoveFrame } from "../review/timeline";

export function frame(ply: number, overrides: Partial<MoveFrame> = {}): MoveFrame {
  return {
    ply,
    san: ply % 2 === 1 ? "e4" : "e5",
    uci: ply % 2 === 1 ? "e2e4" : "e7e5",
    moverIsWhite: ply % 2 === 1,
    isReviewedPlayer: ply % 2 === 1,
    fenBefore: "",
    fenAfter: "",
    whiteClockBefore: null,
    blackClockBefore: null,
    whiteClockAfter: null,
    blackClockAfter: null,
    secondsSpent: null,
    scoreBefore: null,
    scoreAfter: null,
    engineBefore: null,
    engineAfter: null,
    cost: null,
    classification: null,
    k: null,
    candidateCount: null,
    narrowness: ply % 2 === 1 ? "pending" : "inapplicable",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
    ...overrides,
  };
}

export function classified(label: MoveLabel, pointsLost: number) {
  return {
    label,
    symbol: LABEL_COPY[label].symbol,
    pointsLost,
    achievement: label === "brilliant" || label === "great",
  };
}
