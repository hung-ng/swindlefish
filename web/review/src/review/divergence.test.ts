import { describe, expect, it } from "vitest";
import { divergenceReason, formatClock } from "./divergence";

const EVEN = {
  evalCp: 0,
  stmRating: 1600,
  oppRating: 1600,
  stmClock: 300,
  oppClock: 300,
};

describe("formatClock", () => {
  it("renders seconds as m:ss", () => {
    expect(formatClock(74)).toBe("1:14");
    expect(formatClock(9)).toBe("0:09");
    expect(formatClock(0)).toBe("0:00");
  });
});

describe("divergenceReason", () => {
  it("returns null when nothing is clearly driving the gap", () => {
    expect(divergenceReason(EVEN)).toBeNull();
  });

  it("names the mover's clock when they are far behind on time", () => {
    const reason = divergenceReason({ ...EVEN, stmClock: 14, oppClock: 62 });
    expect(reason).toBe("Behind on time — 0:14 against 1:02.");
  });

  it("names the opponent's clock when they are the one in trouble", () => {
    const reason = divergenceReason({ ...EVEN, stmClock: 62, oppClock: 14 });
    expect(reason).toBe("Ahead on time — 1:02 against 0:14.");
  });

  it("names the rating gap when it dominates and clocks are level", () => {
    const reason = divergenceReason({
      ...EVEN,
      stmRating: 1360,
      oppRating: 1600,
    });
    expect(reason).toBe("Rated 240 below your opponent.");
  });

  it("names a rating advantage the same way", () => {
    const reason = divergenceReason({
      ...EVEN,
      stmRating: 1840,
      oppRating: 1600,
    });
    expect(reason).toBe("Rated 240 above your opponent.");
  });

  it("returns null when two inputs contribute near-equally", () => {
    const reason = divergenceReason({
      ...EVEN,
      stmClock: 20,
      oppClock: 20,
      stmRating: 1600,
      oppRating: 1600,
    });
    expect(reason).toBeNull();
  });

  it("never mentions the evaluation, which the engine bar already shows", () => {
    const reason = divergenceReason({ ...EVEN, evalCp: 900 });
    expect(reason).toBeNull();
  });
});
