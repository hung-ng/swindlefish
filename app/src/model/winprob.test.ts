import { describe, expect, it } from "vitest";
import goldens from "./fixtures/goldens.json";
import { COEFFICIENTS, FEATURE_NAMES, INTERCEPT } from "./coefficients";
import { buildFeatures } from "./features";
import { practicalScore } from "./winprob";

describe("committed coefficients", () => {
  it("match the fitted artifact the goldens were generated from", () => {
    expect(COEFFICIENTS).toEqual(goldens.coefficients);
    expect(INTERCEPT).toBe(goldens.intercept);
  });
});

describe("buildFeatures", () => {
  it("returns the fourteen features in fit.py order", () => {
    expect(buildFeatures(0, 1600, 1600, 300, 300)).toHaveLength(FEATURE_NAMES.length);
  });

  it("clamps eval to +/-1000cp so mate scores cannot dominate", () => {
    const atClamp = buildFeatures(1000, 1600, 1600, 300, 300);
    const beyondClamp = buildFeatures(10000, 1600, 1600, 300, 300);
    expect(beyondClamp).toEqual(atClamp);
  });

  it("treats negative clocks as zero", () => {
    expect(buildFeatures(100, 1600, 1600, -5, 300)).toEqual(
      buildFeatures(100, 1600, 1600, 0, 300),
    );
  });
});

describe("practicalScore against Python goldens", () => {
  it("never values a mating side below a draw when the opponent cannot mate", () => {
    const matingSide = {
      evalCp: 10000,
      stmRating: 1600,
      oppRating: 1600,
      stmClock: 2,
      oppClock: 60,
      isMate: true,
      fen: "7k/8/6K1/8/8/8/Q7/8 w - - 0 1",
      side: "w" as const,
    };

    expect(practicalScore(matingSide)).toBeGreaterThanOrEqual(0.5);
  });

  it("floors the mating side without flattening it once the curve clears 0.5", () => {
    // The bound is a floor, not a replacement. Below the crossover (~6s here)
    // every clock reads exactly 0.5; above it the fitted curve passes through
    // untouched and must still separate a comfortable clock from a tight one.
    // A regression that returned 0.5 for every K+Q vs K position would pass the
    // test above while destroying the curve's whole output.
    const matingSide = {
      evalCp: 10000,
      stmRating: 1600,
      oppRating: 1600,
      oppClock: 60,
      isMate: true,
      fen: "7k/8/6K1/8/8/8/Q7/8 w - - 0 1",
      side: "w" as const,
    };
    const at = (stmClock: number) => practicalScore({ ...matingSide, stmClock });

    expect(at(2)).toBe(0.5);
    expect(at(10)).toBeGreaterThan(0.7);
    expect(at(60)).toBeGreaterThan(0.95);
    // Strictly increasing in the mover's own clock, above the clamp.
    expect(at(20)).toBeGreaterThan(at(10));
    expect(at(60)).toBeGreaterThan(at(20));
    // And the clamp never pulls a healthy position *down* to the draw line.
    expect(at(300)).toBeGreaterThan(at(60));
  });

  it("matches every golden case to within 1e-9", () => {
    const c = goldens.cases;
    for (const column of Object.values(c)) expect(column).toHaveLength(9408);
    for (let i = 0; i < c.expected.length; i++) {
      const actual = practicalScore({
        evalCp: c.evalCp[i],
        stmRating: c.stmRating[i],
        oppRating: c.oppRating[i],
        stmClock: c.stmClock[i],
        oppClock: c.oppClock[i],
        isMate: c.isMate[i],
      });
      expect(Math.abs(actual - c.expected[i]), `v2 case ${i}`).toBeLessThan(1e-9);
    }
  });

  it("rises with the evaluation, all else equal", () => {
    const base = { stmRating: 1500, oppRating: 1500, stmClock: 60, oppClock: 60 };
    const worse = practicalScore({ ...base, evalCp: -200 });
    const level = practicalScore({ ...base, evalCp: 0 });
    const better = practicalScore({ ...base, evalCp: 200 });
    expect(worse).toBeLessThan(level);
    expect(level).toBeLessThan(better);
  });

  it("penalises the mover for being short of time when winning", () => {
    const base = { evalCp: 400, stmRating: 1500, oppRating: 1500, oppClock: 120 };
    const rushed = practicalScore({ ...base, stmClock: 4 });
    const comfortable = practicalScore({ ...base, stmClock: 120 });
    expect(rushed).toBeLessThan(comfortable);
  });

  it("rewards the mover when the opponent is the one short of time", () => {
    const base = { evalCp: 400, stmRating: 1500, oppRating: 1500, stmClock: 120 };
    const oppRushed = practicalScore({ ...base, oppClock: 4 });
    const oppComfortable = practicalScore({ ...base, oppClock: 120 });
    expect(oppRushed).toBeGreaterThan(oppComfortable);
  });

  it("stays inside the unit interval at the extremes", () => {
    const extremes = [-10000, 10000];
    for (const evalCp of extremes) {
      const score = practicalScore({
        evalCp,
        stmRating: 900,
        oppRating: 2100,
        stmClock: 0,
        oppClock: 1800,
      });
      expect(score).toBeGreaterThan(0);
      expect(score).toBeLessThan(1);
    }
  });
});
