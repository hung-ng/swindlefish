import { describe, expect, it } from "vitest";
import type { GradedMove } from "./grade";
import { gameVerdicts, type ReviewedGame, type ReviewedPosition } from "./verdict";

const cheap: GradedMove = {
  cost: 0.01,
  scoreBefore: 0.6,
  scoreAfter: 0.59,
  baseLabel: "good",
  k: 12,
  candidateCount: 20,
  narrowNote: null,
};

function position(ply: number, evalCp: number, stmClock: number): ReviewedPosition {
  return {
    ply,
    input: { evalCp, stmRating: 1500, oppRating: 1500, stmClock, oppClock: 120 },
    graded: cheap,
    classification: {
      label: "good",
      symbol: null,
      pointsLost: 1,
      achievement: false,
    },
    afterEvalCp: 0,
    moverIsWhite: true,
    isReviewedPlayer: true,
    wasNarrowWin: false,
    threwNarrowWin: false,
  };
}

function game(positions: ReviewedPosition[], result: ReviewedGame["result"]): ReviewedGame {
  return { id: "g1", initialClock: 180, result, positions };
}

describe("gameVerdicts", () => {
  it("returns nothing for an empty game", () => {
    expect(gameVerdicts(game([], "draw"))).toEqual([]);
  });

  it("reports a resignation in a position that was still playable", () => {
    // Eval is bad but clocks make the practical score meaningfully above zero.
    const g = game([position(1, 0, 120), position(3, -250, 120)], "loss");
    const verdicts = gameVerdicts(g);
    expect(verdicts.some((v) => v.includes("resigned"))).toBe(true);
  });

  it("names a game decided on the clock", () => {
    // Eval stays level; the practical score falls as the clock drains.
    const g = game(
      [position(1, 20, 170), position(21, 10, 60), position(41, 15, 4)],
      "loss",
    );
    const verdicts = gameVerdicts(g);
    expect(verdicts.some((v) => v.includes("clock"))).toBe(true);
  });

  it("does not blame the clock when the evaluation collapsed", () => {
    const g = game(
      [position(1, 20, 170), position(21, -600, 150), position(41, -900, 140)],
      "loss",
    );
    const verdicts = gameVerdicts(g);
    expect(verdicts.some((v) => v.includes("clock"))).toBe(false);
  });

  it("says nothing about resigning when the game was won", () => {
    const g = game([position(1, 0, 120), position(3, 400, 110)], "win");
    expect(gameVerdicts(g).some((v) => v.includes("resigned"))).toBe(false);
  });

  it("counts thrown narrow wins in the singular and plural", () => {
    const narrowPosition = (ply: number): ReviewedPosition => ({
      ...position(ply, 500, 120),
      wasNarrowWin: true,
      threwNarrowWin: true,
    });

    const one = gameVerdicts(game([narrowPosition(5)], "loss"));
    expect(one.some((v) => v.includes("1 winning position here had"))).toBe(true);

    const two = gameVerdicts(game([narrowPosition(5), narrowPosition(9)], "loss"));
    expect(two.some((v) => v.includes("2 winning positions here had"))).toBe(true);
  });
});
