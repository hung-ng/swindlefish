import { describe, expect, it } from "vitest";
import { disagreementNote, engineBarScore, filledCells } from "./DivergenceBar";

describe("engineBarScore", () => {
  it("is a half at a level evaluation", () => {
    expect(engineBarScore(0)).toBeCloseTo(0.5, 10);
  });

  it("rises with the evaluation", () => {
    expect(engineBarScore(300)).toBeGreaterThan(engineBarScore(0));
    expect(engineBarScore(-300)).toBeLessThan(engineBarScore(0));
  });
});

describe("filledCells", () => {
  it("fills no cells at zero and all eight at one", () => {
    expect(filledCells(0)).toBe(0);
    expect(filledCells(1)).toBe(8);
  });

  it("fills four cells at an even position", () => {
    expect(filledCells(0.5)).toBe(4);
  });

  it("rounds to the nearest cell", () => {
    expect(filledCells(0.62)).toBe(5);
    expect(filledCells(0.06)).toBe(0);
  });

  it("clamps out-of-range input rather than overflowing the track", () => {
    expect(filledCells(-0.5)).toBe(0);
    expect(filledCells(1.5)).toBe(8);
  });
});

describe("disagreementNote", () => {
  it("says nothing when the two readings are close", () => {
    expect(disagreementNote(0.52, 0.5)).toBeNull();
  });

  it("reports a practical reading above the engine's", () => {
    expect(disagreementNote(0.7, 0.5)).toBe(
      "For these two players on these clocks, 20 points better than the engine reads it.",
    );
  });

  it("reports a practical reading below the engine's", () => {
    expect(disagreementNote(0.3, 0.5)).toBe(
      "For these two players on these clocks, 20 points worse than the engine reads it.",
    );
  });
});
