import { describe, expect, it } from "vitest";
import goldens from "./fixtures/goldensV34.json";
import { COEFFICIENTS_V34, INTERCEPT_V34 } from "./coefficientsV34";
import { FEATURE_NAMES_V34 } from "./featuresV34";
import { practicalScore } from "./winprob";

describe("v3.4 coefficients", () => {
  it("match the fit the goldens were generated from", () => {
    expect(goldens.featureSet).toBe("v3_flag_inc_r");
    expect([...FEATURE_NAMES_V34]).toEqual(goldens.featureNames);
    expect(COEFFICIENTS_V34).toEqual(goldens.coefficients);
    expect(INTERCEPT_V34).toBe(goldens.intercept);
  });
});

describe("practicalScore with the v3.4 curve", () => {
  it("matches every guaranteed Python golden to within 1e-9", () => {
    const c = goldens.cases;
    for (const column of Object.values(c)) expect(column).toHaveLength(12375);
    for (let i = 0; i < c.expected.length; i++) {
      const actual = practicalScore(
        {
          evalCp: c.evalCp[i],
          stmRating: c.stmRating[i],
          oppRating: c.oppRating[i],
          stmClock: c.stmClock[i],
          oppClock: c.oppClock[i],
          isMate: c.isMate[i],
          baseSeconds: c.baseSeconds[i],
          increment: c.increment[i],
        },
        "v3.4",
      );
      expect(Math.abs(actual - c.expected[i]), `v3.4 case ${i}`).toBeLessThan(1e-9);
    }
  });

  it("never falls as the eval rises in the low-clock corner that broke E1", () => {
    // Rating 900, both clocks 0 to 2s, 0+1 and 3+0: E1 scored 0.60 ten pawns
    // down and 0.35 ten pawns up here.
    for (const [baseSeconds, increment] of [
      [0, 1],
      [180, 0],
    ]) {
      for (const clock of [0, 0.5, 1, 2]) {
        let previous = -Infinity;
        for (let evalCp = -1000; evalCp <= 1000; evalCp += 50) {
          const score = practicalScore(
            {
              evalCp,
              stmRating: 900,
              oppRating: 900,
              stmClock: clock,
              oppClock: clock,
              baseSeconds,
              increment,
            },
            "v3.4",
          );
          expect(score).toBeGreaterThanOrEqual(previous);
          previous = score;
        }
      }
    }
  });

  it("falls back to 3+0-style inputs when the time control is unknown", () => {
    const input = { evalCp: 300, stmRating: 1500, oppRating: 1500, stmClock: 30, oppClock: 30 };
    expect(practicalScore(input, "v3.4")).toBe(
      practicalScore({ ...input, baseSeconds: 180, increment: 0 }, "v3.4"),
    );
  });

  it("leaves the default curve on v2", () => {
    const input = {
      evalCp: 300,
      stmRating: 1500,
      oppRating: 1500,
      stmClock: 30,
      oppClock: 30,
      baseSeconds: 180,
      increment: 2,
    };
    expect(practicalScore(input)).toBe(practicalScore(input, "v2"));
    expect(practicalScore(input)).not.toBe(practicalScore(input, "v3.4"));
  });
});
