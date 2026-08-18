import { describe, expect, it } from "vitest";
import type { Candidate } from "./stockfish";
import { countWinPreserving, isNarrow, isWinning } from "./narrowness";

function candidates(evals: number[]): Candidate[] {
  return evals.map((evalCp, index) => ({
    uci: `m${index}`,
    pv: [`m${index}`],
    evalCp,
    isMate: false,
    rank: index + 1,
  }));
}

describe("isWinning", () => {
  it("is true when the best move stands at +300 or better", () => {
    expect(isWinning(candidates([300, 100, 50]))).toBe(true);
  });

  it("is false just below the threshold", () => {
    expect(isWinning(candidates([299, 100]))).toBe(false);
  });

  it("is false for an empty candidate list", () => {
    expect(isWinning([])).toBe(false);
  });

  it("does not assume the candidate list is sorted", () => {
    expect(isWinning(candidates([20, 900, 10]))).toBe(true);
  });
});

describe("countWinPreserving", () => {
  it("counts candidates at or above the hold threshold", () => {
    expect(countWinPreserving(candidates([800, 400, 150, 149, -20]))).toBe(3);
  });

  it("is 1 when only the top move holds", () => {
    expect(countWinPreserving(candidates([900, 20, 10, -50]))).toBe(1);
  });

  it("is 0 for an empty list", () => {
    expect(countWinPreserving([])).toBe(0);
  });

  it("counts every candidate when all hold", () => {
    expect(countWinPreserving(candidates([500, 480, 460, 300]))).toBe(4);
  });
});

describe("isNarrow", () => {
  it("flags a winning position where at most three moves hold", () => {
    expect(isNarrow(candidates([900, 400, 300, 20, 10]))).toBe(true);
  });

  it("does not flag a winning position with many holding moves", () => {
    expect(isNarrow(candidates([900, 800, 700, 600, 500]))).toBe(false);
  });

  it("does not flag a position that was never winning", () => {
    // Only one move holds +150, but the position is not a win to begin with.
    expect(isNarrow(candidates([200, 20, 10]))).toBe(false);
  });

  it("flags the k=1 case the evidence is strongest about", () => {
    // Plan 013 §3b: k=1 threw the win 28.4% of the time against 1.4% at k>=12.
    expect(isNarrow(candidates([1200, 40, 30, 20]))).toBe(true);
    expect(countWinPreserving(candidates([1200, 40, 30, 20]))).toBe(1);
  });
});
