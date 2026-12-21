import { describe, expect, it } from "vitest";
import { positionClockTax } from "../model/clockTax";
import type { MoveLabel } from "./classification";
import { completedGameSummary } from "./gameSummary";
import type { MoveFrame } from "./timeline";
import type { ReviewedGame, ReviewedPosition } from "./verdict";

function frame(
  ply: number,
  san: string,
  label: MoveLabel,
  cost: number,
  overrides: Partial<MoveFrame> = {},
): MoveFrame {
  const achievement = label === "brilliant" || label === "great";
  return {
    ply,
    san,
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
    scoreAfter: Math.max(0, 0.6 - cost),
    engineBefore: 0.62,
    engineAfter: Math.max(0, 0.62 - cost),
    cost,
    classification: {
      label,
      symbol: label === "blunder" ? "??" : label === "mistake" ? "?" : label === "great" ? "!" : label === "best" ? "★" : null,
      pointsLost: Math.round(cost * 100),
      achievement,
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

function position(frameValue: MoveFrame, stmClock?: number): ReviewedPosition {
  return {
    ply: frameValue.ply,
    input: {
      evalCp: 0,
      stmRating: 1800,
      oppRating: 1800,
      stmClock: stmClock ?? (frameValue.moverIsWhite ? frameValue.whiteClockBefore : frameValue.blackClockBefore) ?? 90,
      oppClock: 90,
    },
    graded: {
      cost: frameValue.cost ?? 0,
      scoreBefore: frameValue.scoreBefore ?? 0.5,
      scoreAfter: frameValue.scoreAfter ?? 0.5,
      baseLabel: "good",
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

function game(
  frames: MoveFrame[],
  result: ReviewedGame["result"] = "loss",
  initialClock: number | null = null,
  clocks: number[] = [],
): ReviewedGame {
  return {
    id: "g1",
    initialClock,
    result,
    positions: frames.map((item, index) => position(item, clocks[index])),
  };
}

describe("completedGameSummary", () => {
  it("describes a positive turn followed by the decisive negative turn", () => {
    const frames = [
      frame(47, "Rxe6", "great", 0),
      frame(61, "Qf6", "blunder", 0.38),
    ];
    const summary = completedGameSummary({ game: game(frames), frames });
    expect(summary.headline).toBe("You fought back, then one move decided it.");
    expect(summary.detail).toContain("24.Rxe6");
    expect(summary.detail).toContain("31.Qf6");
  });

  it("uses recovery and conversion templates only when their evidence exists", () => {
    const recovery = [
      frame(15, "Qd2", "mistake", 0.14),
      frame(27, "Rxe5", "great", 0),
    ];
    expect(completedGameSummary({ game: game(recovery, "draw"), frames: recovery }).headline)
      .toBe("You recovered and found your way back.");

    const conversion = [frame(19, "Bxh7", "great", 0)];
    expect(completedGameSummary({ game: game(conversion, "win"), frames: conversion }).headline)
      .toBe("You found the key moment and converted it.");
  });

  it("does not claim a positive turn was converted in a draw or loss", () => {
    const positive = [frame(19, "Bxh7", "great", 0)];

    for (const result of ["draw", "loss"] as const) {
      const summary = completedGameSummary({ game: game(positive, result), frames: positive });
      expect(summary.headline).toBe("You found the game's strongest positive turn.");
      expect(summary.headline).not.toContain("converted");
    }
  });

  it("keeps quiet games factual", () => {
    const frames = [frame(1, "e4", "good", 0.01)];
    const summary = completedGameSummary({ game: game(frames), frames });
    expect(summary.headline).toBe("The game stayed within a narrow practical range.");
    expect(summary.moments).toEqual([]);
  });

  it("uses the clock-led template only when the measured effect clears its gate", () => {
    const frames = [frame(21, "Qd3", "good", 0.01, {
      whiteClockBefore: 8,
      blackClockBefore: 120,
    })];
    const reviewed = game(frames, "loss", 180, [8]);
    reviewed.positions[0].input.evalCp = 300;
    reviewed.positions[0].input.oppClock = 120;
    expect(completedGameSummary({ game: reviewed, frames }).headline).toBe(
      "The position stayed close, but time pressure changed its practical value.",
    );
  });

  it("counts reviewed-player labels only and initializes every label", () => {
    const frames = [
      frame(1, "e4", "best", 0),
      frame(2, "e5", "blunder", 0.3, { isReviewedPlayer: false }),
    ];
    const counts = completedGameSummary({ game: game(frames), frames }).labelCounts;
    expect(counts.best).toBe(1);
    expect(counts.blunder).toBe(0);
    expect(Object.keys(counts)).toHaveLength(7);
  });

  it("builds reviewed-perspective arc points, omits unknowns, and clamps clock ratios", () => {
    const frames = [
      frame(1, "e4", "great", 0, { whiteClockBefore: 240 }),
      frame(2, "e5", "good", 0, { scoreAfter: null }),
    ];
    const summary = completedGameSummary({ game: game(frames, "win", 180), frames });
    expect(summary.arc).toHaveLength(1);
    expect(summary.arc[0]).toMatchObject({
      ply: 1,
      practical: 0.6,
      engine: 0.62,
      clockRatio: 1,
    });
    expect(summary.arc[0].moment?.classification.label).toBe("great");
  });

  it("omits an undefined ratio for a game starting on increment alone", () => {
    const frames = [frame(1, "e4", "good", 0, { whiteClockBefore: 0 })];
    const summary = completedGameSummary({ game: game(frames, "win", 0), frames });
    expect(summary.arc[0].clockRatio).toBeNull();
  });

  it("reports average and largest local clock effects without clamping", () => {
    const frames = [
      frame(1, "e4", "good", 0),
      frame(3, "Nf3", "good", 0),
      frame(5, "Bb5", "good", 0),
    ];
    const clocks = [170, 40, 4];
    const reviewed = game(frames, "loss", 180, clocks);
    const expected = reviewed.positions.map((row) => positionClockTax(row.input, row.input.stmClock + 10));
    const clock = completedGameSummary({ game: reviewed, frames }).clock!;
    expect(clock.averageEffect).toBeCloseTo(expected.reduce((a, b) => a + b, 0) / 3);
    expect(clock.largestCost?.referenceClock).toBe(14);
    expect(clock.largestCost?.effect).toBeCloseTo(Math.max(...expected));
    expect(clock.largestCost?.actualClock).toBe(4);
  });

  it("does not count the same pressure twenty times", () => {
    const frames = Array.from({ length: 20 }, (_, index) =>
      frame(index * 2 + 1, `M${index + 1}`, "good", 0),
    );
    const reviewed = game(frames, "loss", 180, Array(20).fill(8));
    for (const row of reviewed.positions) {
      row.input.evalCp = 300;
      row.input.oppClock = 120;
    }
    expect(completedGameSummary({ game: reviewed, frames }).clock!.averageEffect).toBeCloseTo(positionClockTax(reviewed.positions[0].input, 18));
  });

  it("keeps an exact decided final point in the game arc", () => {
    const frames = [frame(61, "Qh7#", "best", 0, {
      scoreAfter: 1,
      engineAfter: 1,
    })];
    const summary = completedGameSummary({ game: game(frames, "win", 180), frames });
    expect(summary.arc.at(-1)).toMatchObject({ practical: 1, engine: 1 });
  });

  it("withholds clock comparison when initial time is unknown", () => {
    const frames = [frame(1, "e4", "good", 0)];
    expect(completedGameSummary({ game: game(frames), frames }).clock).toBeNull();
  });

  it("does not call a negative clock effect a cost", () => {
    const frames = [frame(1, "e4", "good", 0)];
    const summary = completedGameSummary({ game: game(frames, "win", 180, [400]), frames });
    expect(summary.clock?.averageEffect).toBeLessThan(0);
    expect(summary.clock?.largestCost).toBeNull();
  });
});
