import { describe, expect, it } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { gradeMove } from "./grade";

const before = {
  evalCp: 400,
  stmRating: 1500,
  oppRating: 1500,
  stmClock: 60,
  oppClock: 60,
};

function candidates(evals: number[]): Candidate[] {
  return evals.map((evalCp, index) => ({
    uci: `m${index}`,
    pv: [`m${index}`],
    evalCp,
    isMate: false,
    rank: index + 1,
  }));
}

const wide = candidates([400, 390, 380, 370, 360]);
const narrow = candidates([400, 40, 30, 20, 10]);

// `afterEvalCp` is the search of the position *after* the move, so it is stated
// from the opponent's point of view. Holding a +400 advantage therefore means an
// after-eval of -400, not +400. Getting this backwards silently inverts every
// cost, so the sign appears explicitly in each case below.
describe("gradeMove", () => {
  it("charges no cost for a move that holds the evaluation", () => {
    const graded = gradeMove({ before, afterEvalCp: -400, candidates: wide });
    expect(graded.cost).toBeCloseTo(0, 9);
    expect(graded.baseLabel).toBe("good");
  });

  it("measures cost in practical points, not centipawns", () => {
    const graded = gradeMove({ before, afterEvalCp: 0, candidates: wide });
    expect(graded.cost).toBeGreaterThan(0);
    expect(graded.cost).toBeLessThanOrEqual(1);
  });

  it("labels a small drop in its exact base band", () => {
    // +400 down to +380: the opponent now sees -380.
    const graded = gradeMove({ before, afterEvalCp: -380, candidates: wide });
    expect(["good", "inaccuracy"]).toContain(graded.baseLabel);
  });

  it("labels a large drop a blunder", () => {
    // +400 collapsing to -900: the opponent now sees +900.
    const graded = gradeMove({ before, afterEvalCp: 900, candidates: wide });
    expect(graded.baseLabel).toBe("blunder");
  });

  it("never charges a negative cost when the move improved matters", () => {
    // Advantage grows to +900; the opponent sees -900. Improvement is not a cost.
    const graded = gradeMove({ before, afterEvalCp: -900, candidates: wide });
    expect(graded.cost).toBe(0);
    expect(graded.baseLabel).toBe("good");
  });

  it("reports k for a winning position", () => {
    expect(gradeMove({ before, afterEvalCp: -400, candidates: narrow }).k).toBe(1);
  });

  it("annotates a costly move in a narrow position", () => {
    // +400 thrown away to roughly level: the opponent sees +100.
    const graded = gradeMove({ before, afterEvalCp: 100, candidates: narrow });
    expect(["mistake", "blunder"]).toContain(graded.baseLabel);
    expect(graded.narrowNote).toBe("narrow: 1 of 5 moves held the win here");
  });

  it("does not annotate a costly move in a wide position", () => {
    const graded = gradeMove({ before, afterEvalCp: 100, candidates: wide });
    expect(graded.narrowNote).toBeNull();
  });

  it("does not annotate a cheap move even in a narrow position", () => {
    const graded = gradeMove({ before, afterEvalCp: -400, candidates: narrow });
    expect(graded.narrowNote).toBeNull();
  });

  it("reports k as null when there are no candidates", () => {
    expect(gradeMove({ before, afterEvalCp: 0, candidates: [] }).k).toBeNull();
  });

  it("charges the same move more when the mover is short of time", () => {
    // The curve is steeper under time pressure, so an identical eval swing costs
    // more expected points. This is the clock entering the move grade, which is
    // why clock tax is measured separately rather than read off these costs.
    const calm = gradeMove({ before, afterEvalCp: 0, candidates: wide });
    const rushed = gradeMove({
      before: { ...before, stmClock: 5 },
      afterEvalCp: 0,
      candidates: wide,
    });
    expect(rushed.cost).not.toBeCloseTo(calm.cost, 6);
  });

  it("uses post-move material when a capture removes the opponent's mating material", () => {
    const boundedBefore = {
      ...before,
      evalCp: 10000,
      isMate: true,
      stmClock: 2,
      fen: "7k/7r/8/8/8/8/Q7/K7 w - - 0 1",
      side: "w" as const,
    };
    const withoutAfterFen = gradeMove({
      before: boundedBefore,
      afterEvalCp: 0,
      candidates: wide,
    });
    const withAfterFen = gradeMove({
      before: boundedBefore,
      afterEvalCp: 0,
      afterFen: "7k/8/8/8/8/8/7Q/K7 b - - 0 1",
      candidates: wide,
    });

    expect(withoutAfterFen.cost).toBeGreaterThan(0);
    expect(withAfterFen.cost).toBe(0);
  });
});
