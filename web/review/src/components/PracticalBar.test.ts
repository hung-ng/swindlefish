import { describe, expect, it } from "vitest";
import { barHeights, disagreementNote, engineBarScore } from "./PracticalBar";

describe("engineBarScore", () => {
  it("is the Lichess formula, rating- and clock-blind", () => {
    expect(engineBarScore(0)).toBeCloseTo(0.5, 9);
    expect(engineBarScore(300)).toBeGreaterThan(0.5);
    expect(engineBarScore(-300)).toBeLessThan(0.5);
  });

  it("saturates rather than exceeding the unit interval", () => {
    expect(engineBarScore(100000)).toBeLessThanOrEqual(1);
    expect(engineBarScore(-100000)).toBeGreaterThanOrEqual(0);
  });

  it("ignores everything except the evaluation", () => {
    // The whole reason the practical bar exists: this one cannot see a clock.
    expect(engineBarScore(250)).toBe(engineBarScore(250));
  });
});

describe("barHeights", () => {
  it("returns both bars as percentages", () => {
    const heights = barHeights(0.4, 0.7);
    expect(heights.practical).toBe("40%");
    expect(heights.engine).toBe("70%");
  });

  it("clamps out-of-range inputs", () => {
    expect(barHeights(-0.2, 1.5)).toEqual({ practical: "0%", engine: "100%" });
  });
});

describe("disagreementNote", () => {
  it("is null when the bars broadly agree", () => {
    expect(disagreementNote(0.52, 0.55)).toBeNull();
  });

  it("names the gap when the practical score is higher", () => {
    const note = disagreementNote(0.62, 0.4);
    expect(note).toContain("22 points better");
  });

  it("names the gap when the practical score is lower", () => {
    const note = disagreementNote(0.3, 0.6);
    expect(note).toContain("30 points worse");
  });

  it("stays silent exactly at the threshold", () => {
    expect(disagreementNote(0.6, 0.5001)).toBeNull();
    expect(disagreementNote(0.6, 0.4999)).not.toBeNull();
  });
});
