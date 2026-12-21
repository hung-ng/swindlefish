import { describe, expect, it } from "vitest";
import { ACTIVE_CURVE, DEFAULT_CURVE, curveFromEnv } from "./curve";
import { buildFeaturesV34, FEATURE_NAMES_V34, isEvalFeature } from "./featuresV34";
import { guardedLogit } from "./winprob";

describe("curve switch", () => {
  it("ships v2 until Plan 001's December check passes", () => {
    expect(DEFAULT_CURVE).toBe("v2");
  });

  it("turns v3.4 on only for the exact value", () => {
    expect(curveFromEnv("v3.4")).toBe("v3.4");
    expect(curveFromEnv("v4")).toBe("v4");
    expect(curveFromEnv("v5")).toBe("v5");
    expect(curveFromEnv("v6")).toBe("v6");
    expect(curveFromEnv("v6.1")).toBe("v6.1");
    expect(curveFromEnv("V4")).toBe("v2");
    expect(curveFromEnv(undefined)).toBe("v2");
    expect(curveFromEnv("")).toBe("v2");
    expect(curveFromEnv("v3")).toBe("v2");
    expect(curveFromEnv("V3.4")).toBe("v2");
  });

  it("is v2 in the test build", () => {
    expect(ACTIVE_CURVE).toBe("v2");
  });
});

describe("guardedLogit", () => {
  const evalMask = FEATURE_NAMES_V34.map(isEvalFeature);

  function features(evalCp: number, seed: number): number[] {
    // Fixed non-eval inputs per seed, so only the eval moves along a row.
    const rating = 400 + ((seed * 337) % 2800);
    const stmClock = (seed * 7) % 12;
    const oppClock = (seed * 13) % 30;
    const increment = seed % 3;
    const base = [0, 60, 180, 600][seed % 4];
    return buildFeaturesV34(evalCp, rating, 1500, stmClock, oppClock, false, base, increment);
  }

  function weights(seed: number): number[] {
    // Deterministic pseudo-random weights in [-1, 1].
    let state = seed * 2654435761;
    return FEATURE_NAMES_V34.map(() => {
      state = (state * 1103515245 + 12345) % 2147483648;
      return (state / 2147483648) * 2 - 1;
    });
  }

  it("equals the plain logit when the eval slope is positive", () => {
    const w = FEATURE_NAMES_V34.map((name) => (name === "eval" ? 0.3 : 0));
    for (const evalCp of [-800, -50, 0, 300, 900]) {
      const x = features(evalCp, 1);
      const plain = 0.1 + x.reduce((sum, value, i) => sum + value * w[i], 0);
      expect(guardedLogit(x, w, 0.1, evalMask)).toBeCloseTo(plain, 12);
    }
  });

  it("goes flat at the level value when the eval slope is negative", () => {
    const w = FEATURE_NAMES_V34.map((name) => (name === "eval" ? -0.3 : 0));
    const level = guardedLogit(features(0, 2), w, 0.2, evalMask);
    for (const evalCp of [-800, 300, 900]) {
      expect(guardedLogit(features(evalCp, 2), w, 0.2, evalMask)).toBeCloseTo(level, 12);
    }
  });

  it("never falls as the eval rises, for any weights", () => {
    for (let seed = 1; seed <= 40; seed += 1) {
      const w = weights(seed);
      let previous = -Infinity;
      for (let evalCp = -1000; evalCp <= 1000; evalCp += 25) {
        const z = guardedLogit(features(evalCp, seed), w, 0, evalMask);
        expect(z).toBeGreaterThanOrEqual(previous - 1e-12);
        previous = z;
      }
    }
  });
});
