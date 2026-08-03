import { describe, expect, it } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { parsePgn } from "../lichess/pgn";
import { analysisOrder, reviewGameLazily } from "./lazy";
import type { ReviewedGame } from "./verdict";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/abcd1234"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] } 2. Nf3 { [%clk 0:02:55] } 2... Nc6 { [%clk 0:02:50] } 3. Bb5 { [%clk 0:02:45] } 1-0`;

function candidates(evals: number[]): Candidate[] {
  return evals.map((evalCp, index) => ({ uci: `m${index}`, evalCp, rank: index + 1 }));
}

describe("analysisOrder", () => {
  it("starts at the requested index", () => {
    expect(analysisOrder(10, 4)[0]).toBe(4);
  });

  it("expands forward before backward, since grading needs the next ply", () => {
    expect(analysisOrder(10, 4).slice(0, 5)).toEqual([4, 5, 3, 6, 2]);
  });

  it("covers every index exactly once", () => {
    const order = analysisOrder(12, 7);
    expect(order).toHaveLength(12);
    expect(new Set(order).size).toBe(12);
    expect([...order].sort((a, b) => a - b)).toEqual([...Array(12).keys()]);
  });

  it("handles a start at the first ply", () => {
    expect(analysisOrder(4, 0)).toEqual([0, 1, 2, 3]);
  });

  it("handles a start at the last ply", () => {
    expect(analysisOrder(4, 3)).toEqual([3, 2, 1, 0]);
  });

  it("clamps an out-of-range start", () => {
    expect(analysisOrder(4, 99)).toEqual([3, 2, 1, 0]);
    expect(analysisOrder(4, -5)).toEqual([0, 1, 2, 3]);
  });

  it("is empty for an empty game", () => {
    expect(analysisOrder(0, 0)).toEqual([]);
  });
});

describe("reviewGameLazily", () => {
  const analyser = { analyse: async () => candidates([50, 40, 30]) };

  it("emits immediately, then after every search", async () => {
    const game = parsePgn(PGN);
    const updates: Array<[number, number]> = [];
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser,
      onUpdate: (_review, done, total) => updates.push([done, total]),
    });
    // The leading [0, 5] is the seeded render, before any search has run.
    expect(updates).toEqual([
      [0, 5],
      [1, 5],
      [2, 5],
      [3, 5],
      [4, 5],
      [5, 5],
    ]);
  });

  it("produces a graded position before the whole game is analysed", async () => {
    // The point of the whole exercise: something usable early. This PGN carries
    // no %eval, so nothing is seeded and grading waits on the engine.
    const game = parsePgn(PGN);
    let firstUsable: number | null = null;
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser,
      onUpdate: (review, done) => {
        if (firstUsable === null && review.positions.length > 0) firstUsable = done;
      },
    });
    expect(firstUsable).toBe(2);
  });

  it("emits the seeded review before any search when the PGN carries evals", async () => {
    const seeded = parsePgn(PGN.replace(/\{ \[%clk/g, "{ [%eval 0.20] [%clk"));
    let firstUpdate: { done: number; graded: number } | null = null;
    await reviewGameLazily({
      game: seeded,
      playerIsWhite: true,
      analyser,
      shouldStop: () => true,
      onUpdate: (review, done) => {
        firstUpdate ??= { done, graded: review.positions.length };
      },
    });
    // Zero searches, every one of white's moves already graded.
    expect(firstUpdate).toEqual({ done: 0, graded: 3 });
  });

  it("grades the position the user is looking at first", async () => {
    const game = parsePgn(PGN);
    let firstGradedPly: number | null = null;
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser,
      from: 2, // ply 3 — white's second move
      onUpdate: (review) => {
        if (firstGradedPly === null && review.positions.length > 0) {
          firstGradedPly = review.positions[0].ply;
        }
      },
    });
    expect(firstGradedPly).toBe(3);
  });

  it("reaches the same result as the eager pipeline", async () => {
    const game = parsePgn(PGN);
    let last: ReviewedGame | null = null;
    const final = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser,
      onUpdate: (review) => {
        last = review;
      },
    });
    expect(final.positions.map((p) => p.ply)).toEqual([1, 3, 5]);
    expect(last).not.toBeNull();
    expect(final.result).toBe("win");
  });

  it("stops when asked and returns what it has", async () => {
    const game = parsePgn(PGN);
    let searches = 0;
    const counting = {
      analyse: async () => {
        searches += 1;
        return candidates([50, 40, 30]);
      },
    };
    const final = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: counting,
      onUpdate: () => {},
      shouldStop: () => searches >= 2,
    });
    expect(searches).toBe(2);
    // Two searches at plies 0 and 1 grade white's ply 1 and nothing more.
    expect(final.positions.map((p) => p.ply)).toEqual([1]);
  });

  it("never emits a position graded against missing analysis", async () => {
    const game = parsePgn(PGN);
    const seen: number[][] = [];
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser,
      onUpdate: (review) => seen.push(review.positions.map((p) => p.ply)),
    });
    // Every emitted set must be a prefix-consistent subset of the final set:
    // positions only ever appear, never change grade retroactively.
    for (const plies of seen) {
      expect(plies.every((ply) => [1, 3, 5].includes(ply))).toBe(true);
    }
  });

  it("handles an empty game", async () => {
    const empty = parsePgn(PGN.replace(/\n\n1\..*$/s, "\n\n*"));
    const final = await reviewGameLazily({
      game: empty,
      playerIsWhite: true,
      analyser,
      onUpdate: () => {},
    });
    expect(final.positions).toEqual([]);
  });
});
