import { describe, expect, it } from "vitest";
import featureGoldens from "./featureGoldens.json";
import { buildFeatures } from "./features";
import { FEATURE_NAMES_V34, buildFeaturesV34, isEvalFeature } from "./featuresV34";

type Input = [number, number, number, number, number, boolean, number, number];

describe("buildFeaturesV34 against Python feature vectors", () => {
  it("names the same 21 features as fit.py's v3_flag_inc_r", () => {
    expect(featureGoldens.featureSet).toBe("v3_flag_inc_r");
    expect([...FEATURE_NAMES_V34]).toEqual(featureGoldens.featureNames);
  });

  it("matches every golden vector to within 1e-12", () => {
    const inputs = featureGoldens.inputs as Input[];
    expect(inputs.length).toBeGreaterThan(4000);
    inputs.forEach((input, i) => {
      const [evalCp, stmRating, oppRating, stmClock, oppClock, isMate, base, increment] = input;
      const actual = buildFeaturesV34(
        evalCp,
        stmRating,
        oppRating,
        stmClock,
        oppClock,
        isMate,
        base,
        increment,
      );
      const expected = featureGoldens.features[i];
      expect(actual).toHaveLength(expected.length);
      actual.forEach((value, j) => {
        expect(Math.abs(value - expected[j])).toBeLessThan(1e-12);
      });
    });
  });

  it("agrees with the v2 port on the first fourteen features at increment 0", () => {
    // With no increment, every credited clock is the raw clock, so the v2 block
    // must come out identical. Catches a credit applied where it should not be.
    const v34 = buildFeaturesV34(250, 1400, 1700, 12, 40, false, 180, 0);
    const v2 = buildFeatures(250, 1400, 1700, 12, 40, false);
    expect(v34.slice(0, 14)).toEqual(v2);
  });

  it("marks exactly the eval terms", () => {
    expect(FEATURE_NAMES_V34.filter(isEvalFeature)).toEqual([
      "eval",
      "eval:clock",
      "eval:rating",
      "eval:opp_clock",
      "eval:rating_diff",
      "eval:scramble",
      "eval:rating2",
      "eval:base_fraction",
      "eval:flag:no_inc",
      "eval:flag:inc",
      "eval:flag:no_inc:rating",
    ]);
  });
});
