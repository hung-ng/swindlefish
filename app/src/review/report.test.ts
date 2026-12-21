import { describe, expect, it } from "vitest";
import type { GradedMove } from "./grade";
import { accountReport, gameClockTax } from "./report";
import type { ReviewedGame, ReviewedPosition } from "./verdict";

const cheap: GradedMove = {
  cost: 0.01,
  scoreBefore: 0.6,
  scoreAfter: 0.59,
  baseLabel: "good",
  k: 12,
  candidateCount: 20,
  narrowNote: null,
};

function position(stmClock: number, threwNarrowWin = false): ReviewedPosition {
  return {
    ply: 1,
    input: { evalCp: 200, stmRating: 1500, oppRating: 1500, stmClock, oppClock: 120 },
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
    wasNarrowWin: threwNarrowWin,
    threwNarrowWin,
  };
}

function game(id: string, positions: ReviewedPosition[]): ReviewedGame {
  return { id, initialClock: 180, result: "loss", positions };
}

/** A reviewed row with sensible defaults, overridable per test. */
function reviewedRow(overrides: {
  ply: number;
  isReviewedPlayer: boolean;
  stmClock?: number;
  threwNarrowWin?: boolean;
}): ReviewedPosition {
  return {
    ply: overrides.ply,
    input: {
      evalCp: 0,
      stmRating: 1800,
      oppRating: 1800,
      stmClock: overrides.stmClock ?? 90,
      oppClock: 90,
    },
    graded: {
      cost: 0,
      scoreBefore: 0.5,
      scoreAfter: 0.5,
      baseLabel: "good" as const,
      k: null,
      candidateCount: 0,
      narrowNote: null,
    },
    classification: {
      label: "good" as const,
      symbol: null,
      pointsLost: 0,
      achievement: false,
    },
    afterEvalCp: 0,
    moverIsWhite: overrides.isReviewedPlayer,
    isReviewedPlayer: overrides.isReviewedPlayer,
    wasNarrowWin: false,
    threwNarrowWin: overrides.threwNarrowWin ?? false,
  };
}

describe("opponent rows do not enter whole-game figures", () => {
  it("computes Clock Tax from the reviewed player's moves only", () => {
    // Plan 018 §5.4: opponent grades are context. Clock Tax is what the reviewed
    // player's OWN clock cost them; taxing the opponent's clock into it would be
    // meaningless.
    const playerOnly = {
      id: "g1",
      initialClock: 180,
      result: "loss" as const,
      positions: [reviewedRow({ ply: 1, stmClock: 20, isReviewedPlayer: true })],
    };
    const withOpponent = {
      ...playerOnly,
      positions: [
        ...playerOnly.positions,
        reviewedRow({ ply: 2, stmClock: 5, isReviewedPlayer: false }),
      ],
    };
    expect(gameClockTax(withOpponent)).toBe(gameClockTax(playerOnly));
  });

  it("counts thrown narrow wins from the reviewed player only", () => {
    const g = {
      id: "g1",
      initialClock: 180,
      result: "loss" as const,
      positions: [
        reviewedRow({ ply: 1, isReviewedPlayer: true, threwNarrowWin: true }),
        reviewedRow({ ply: 2, isReviewedPlayer: false, threwNarrowWin: true }),
      ],
    };
    expect(accountReport([g]).thrownNarrowWins).toBe(1);
  });
});

describe("accountReport", () => {
  it("is empty for no games", () => {
    expect(accountReport([])).toEqual({
      games: 0,
      clockTax: 0,
      thrownNarrowWins: 0,
      worstGameId: null,
    });
  });

  it("counts the games reviewed", () => {
    expect(accountReport([game("a", [position(60)]), game("b", [position(60)])]).games).toBe(2);
  });

  it("weights games equally and skips unavailable clocks", () => {
    const a = game("a", [position(5), position(5)]);
    const b = game("b", [position(180)]);
    const missing = { ...a, initialClock: null };
    expect(accountReport([a, b, missing]).clockTax).toBeCloseTo(gameClockTax(a) / 2, 12);
  });

  it("charges no tax when every clock sat at the starting time", () => {
    const report = accountReport([game("a", [position(180), position(180)])]);
    expect(report.clockTax).toBeCloseTo(0, 9);
  });

  it("counts thrown narrow wins", () => {
    const report = accountReport([
      game("a", [position(60, true), position(60, false)]),
      game("b", [position(60, true)]),
    ]);
    expect(report.thrownNarrowWins).toBe(2);
  });

  it("names the game with the largest clock tax", () => {
    const report = accountReport([
      game("mild", [position(150)]),
      game("severe", [position(3)]),
    ]);
    expect(report.worstGameId).toBe("severe");
  });

  it("credits a player who finished with more time than they started", () => {
    // An increment can leave a player above their starting clock. That is a
    // negative tax — the clock earned them points — and must not be clamped
    // away, or the headline silently only ever counts losses.
    expect(gameClockTax(game("gained", [position(400)]))).toBeLessThan(0);
  });

  it("keeps the average stable for repeated clock pressure", () => {
    const one = gameClockTax(game("a", [position(5)]));
    const three = gameClockTax(game("a", [position(5), position(5), position(5)]));
    expect(three).toBeCloseTo(one, 9);
  });
});
