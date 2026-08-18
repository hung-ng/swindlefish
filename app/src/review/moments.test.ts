import { describe, expect, it } from "vitest";
import type { MoveLabel } from "./classification";
import { selectMoments } from "./moments";
import type { MoveFrame } from "./timeline";
import type { ReviewedGame, ReviewedPosition } from "./verdict";

function frame(ply: number, label: MoveLabel, overrides: Partial<MoveFrame> = {}): MoveFrame {
  const pointsLost = label === "blunder" ? 30 : label === "mistake" ? 14 : 0;
  return {
    ply,
    san: `M${ply}`,
    uci: "a2a3",
    moverIsWhite: ply % 2 === 1,
    isReviewedPlayer: true,
    fenBefore: "",
    fenAfter: "",
    whiteClockBefore: 90,
    blackClockBefore: 90,
    whiteClockAfter: 89,
    blackClockAfter: 89,
    secondsSpent: 1,
    scoreBefore: 0.6,
    scoreAfter: 0.6 - pointsLost / 100,
    engineBefore: 0.6,
    engineAfter: 0.6,
    cost: pointsLost / 100,
    classification: {
      label,
      symbol: label === "blunder" ? "??" : label === "mistake" ? "?" : label === "great" ? "!" : label === "best" ? "★" : null,
      pointsLost,
      achievement: label === "brilliant" || label === "great",
    },
    k: null,
    candidateCount: null,
    narrowness: "known",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
    ...overrides,
  };
}

function position(frameValue: MoveFrame): ReviewedPosition {
  return {
    ply: frameValue.ply,
    input: {
      evalCp: 0,
      stmRating: 1800,
      oppRating: 1800,
      stmClock: frameValue.moverIsWhite
        ? frameValue.whiteClockBefore ?? 90
        : frameValue.blackClockBefore ?? 90,
      oppClock: 90,
    },
    graded: {
      cost: frameValue.cost ?? 0,
      scoreBefore: frameValue.scoreBefore ?? 0.5,
      scoreAfter: frameValue.scoreAfter ?? 0.5,
      baseLabel: frameValue.classification?.label ?? "good",
      k: frameValue.k,
      candidateCount: frameValue.candidateCount ?? 0,
      narrowNote: frameValue.narrowNote,
    },
    classification: frameValue.classification,
    afterEvalCp: 0,
    moverIsWhite: frameValue.moverIsWhite,
    isReviewedPlayer: frameValue.isReviewedPlayer,
    wasNarrowWin: frameValue.wasNarrowWin,
    threwNarrowWin: frameValue.threwNarrowWin,
  };
}

function game(frames: MoveFrame[], initialClock: number | null = 180): ReviewedGame {
  return {
    id: "g1",
    initialClock,
    result: "loss",
    positions: frames.map(position),
  };
}

describe("selectMoments", () => {
  it("keeps both polarities, caps at five, and restores chronology", () => {
    const frames = [
      frame(8, "great"),
      frame(18, "mistake"),
      frame(30, "blunder"),
      frame(38, "great"),
      frame(46, "mistake"),
      frame(52, "blunder"),
    ];
    const moments = selectMoments({ game: game(frames), frames });
    expect(moments).toHaveLength(5);
    expect(moments.some((moment) => moment.polarity === "positive")).toBe(true);
    expect(moments.some((moment) => moment.polarity === "negative")).toBe(true);
    expect(moments.map((moment) => moment.ply)).toEqual(
      [...moments.map((moment) => moment.ply)].sort((a, b) => a - b),
    );
  });

  it("does not pad a quiet game", () => {
    const frames = [frame(1, "best"), frame(3, "good"), frame(5, "good")];
    expect(selectMoments({ game: game(frames, null), frames })).toEqual([]);
  });

  it("keeps one card when a blunder also threw a narrow win", () => {
    const frames = [frame(9, "blunder", {
      threwNarrowWin: true,
      wasNarrowWin: true,
      k: 1,
      candidateCount: 20,
    })];
    const moments = selectMoments({ game: game(frames), frames });
    expect(moments).toHaveLength(1);
    expect(moments[0].evidence).toBe("1 of 20 moves held the win");
  });

  it("ignores opponent classifications", () => {
    const opponent = frame(2, "blunder", { isReviewedPlayer: false });
    expect(selectMoments({ game: game([opponent]), frames: [opponent] })).toEqual([]);
  });
});
