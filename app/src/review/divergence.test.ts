import { describe, expect, it } from "vitest";
import { FEATURE_NAMES } from "../model/coefficients";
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

  // 320 points, not 240: the v2 refit moved `rating_diff` from -0.3455 to
  // -0.3020, which raised the gap needed to clear MIN_CONTRIBUTION from 232 to
  // 265 points. 240 sat inside that band and is no longer named. Using a gap
  // clear of the boundary keeps this test about *which driver is named* rather
  // than about where the threshold happens to fall.
  it("names the rating gap when it dominates and clocks are level", () => {
    const reason = divergenceReason({
      ...EVEN,
      stmRating: 1280,
      oppRating: 1600,
    });
    expect(reason).toBe("Rated 320 below your opponent.");
  });

  it("names a rating advantage the same way", () => {
    const reason = divergenceReason({
      ...EVEN,
      stmRating: 1920,
      oppRating: 1600,
    });
    expect(reason).toBe("Rated 320 above your opponent.");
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

describe("driver classification", () => {
  // The indices used to be literals ([1,3,5,6] / [2,4,7]) against the original
  // eight-feature vector. Adding features in ADR 018 left the new clock terms out
  // of the totals silently -- the shares stayed plausible while being wrong. These
  // tests fail if a future refit adds a feature that nothing classifies.
  it("classifies every non-eval, non-mate feature as clock or rating", () => {
    const unclassified = FEATURE_NAMES.filter(
      (name) =>
        name !== "eval" &&
        !name.startsWith("mate") &&
        !(name.includes("clock") || name.includes("panic") || name.includes("scramble")) &&
        !name.includes("rating"),
    );
    expect(unclassified).toEqual([]);
  });

  it("counts the scramble clock terms as clock drivers", () => {
    // eval:scramble contains "eval" but is clock-driven; scramble_level is a pure
    // clock level. Both must land on the clock side or time trouble is understated.
    const reason = divergenceReason({ ...EVEN, evalCp: 300, stmClock: 4, oppClock: 240 });
    expect(reason).toContain("Behind on time");
  });
});
