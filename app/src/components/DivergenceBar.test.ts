import { describe, expect, it } from "vitest";
import { decidedScore, engineBarScore } from "./DivergenceBar";

describe("engineBarScore", () => {
  it("is a half at a level evaluation", () => {
    expect(engineBarScore(0)).toBeCloseTo(0.5, 10);
  });

  it("rises with the evaluation", () => {
    expect(engineBarScore(300)).toBeGreaterThan(engineBarScore(0));
    expect(engineBarScore(-300)).toBeLessThan(engineBarScore(0));
  });
});

describe("decidedScore", () => {
  it("gives the win to whoever the result names, from the reviewed player's side", () => {
    expect(decidedScore("checkmate", "1-0", true)).toBe(1);
    expect(decidedScore("checkmate", "1-0", false)).toBe(0);
    expect(decidedScore("checkmate", "0-1", false)).toBe(1);
  });

  it("treats a fallen flag as just as final as mate", () => {
    expect(decidedScore("timeout", "1-0", true)).toBe(1);
    expect(decidedScore("timeout", "0-1", true)).toBe(0);
  });

  it("keeps the evaluation on a resignation", () => {
    // The "resigned while still playable" verdict reads this position. Snapping
    // the bar to zero would contradict the sentence printed beneath it.
    expect(decidedScore("resignation", "1-0", true)).toBeNull();
  });

  it("keeps the evaluation on an unfinished game", () => {
    expect(decidedScore("unknown", "*", true)).toBeNull();
  });

  it("halves a drawn ending for either side", () => {
    expect(decidedScore("stalemate", "1/2-1/2", true)).toBe(0.5);
    expect(decidedScore("insufficient-material", "1/2-1/2", true)).toBe(0.5);
    expect(decidedScore("repetition", "1/2-1/2", false)).toBe(0.5);
    expect(decidedScore("fifty-move", "1/2-1/2", true)).toBe(0.5);
    expect(decidedScore("agreement", "1/2-1/2", false)).toBe(0.5);
    expect(decidedScore("draw", "1/2-1/2", false)).toBe(0.5);
  });

  it("refuses to invent a winner when the result contradicts the ending", () => {
    expect(decidedScore("checkmate", "*", true)).toBe(0.5);
  });
});
