import { describe, expect, it } from "vitest";
import goldens from "./goldens.json";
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
  it("matches every golden case to within 1e-9", () => {
    for (const c of goldens.cases) {
      const actual = practicalScore({
        evalCp: c.evalCp,
        stmRating: c.stmRating,
        oppRating: c.oppRating,
        stmClock: c.stmClock,
        oppClock: c.oppClock,
        isMate: c.isMate,
      });
      expect(Math.abs(actual - c.expected)).toBeLessThan(1e-9);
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
