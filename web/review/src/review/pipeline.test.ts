import { describe, expect, it } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { parsePgn } from "../lichess/pgn";
import { assembleReview, reviewGame, type Analyser } from "./pipeline";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/abcd1234"]
[White "alice"]
[Black "bob"]
[Result "0-1"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:55] } 2. Nf3 { [%clk 0:00:04] } 0-1`;

/** Returns a fixed candidate list for every position. */
function fakeAnalyser(evals: number[]): Analyser {
  const candidates: Candidate[] = evals.map((evalCp, index) => ({
    uci: `m${index}`,
    evalCp,
    rank: index + 1,
  }));
  return { analyse: async () => candidates };
}

describe("reviewGame", () => {
  it("reviews only the requested player's moves", async () => {
    const game = parsePgn(PGN);
    const reviewed = await reviewGame(game, true, fakeAnalyser([50, 40, 30]));
    // White moved at plies 1 and 3.
    expect(reviewed.positions.map((p) => p.ply)).toEqual([1, 3]);
  });

  it("reviews black's moves when asked", async () => {
    const game = parsePgn(PGN);
    const reviewed = await reviewGame(game, false, fakeAnalyser([50, 40, 30]));
    expect(reviewed.positions.map((p) => p.ply)).toEqual([2]);
  });

  it("carries the game result from the player's side", async () => {
    const game = parsePgn(PGN);
    expect((await reviewGame(game, true, fakeAnalyser([50]))).result).toBe("loss");
    expect((await reviewGame(game, false, fakeAnalyser([50]))).result).toBe("win");
  });

  it("reports a draw as a draw for both sides", async () => {
    const drawn = parsePgn(PGN.replace('[Result "0-1"]', '[Result "1/2-1/2"]'));
    expect((await reviewGame(drawn, true, fakeAnalyser([50]))).result).toBe("draw");
    expect((await reviewGame(drawn, false, fakeAnalyser([50]))).result).toBe("draw");
  });

  it("uses the player's own clock and rating for the model input", async () => {
    const game = parsePgn(PGN);
    const reviewed = await reviewGame(game, true, fakeAnalyser([50]));
    const last = reviewed.positions[reviewed.positions.length - 1];
    // 018 §7.1: white reached ply 3 with the 180s that ply 1's tag left them and
    // spent the game down to 0:00:04 *playing* it. The reading that belongs in
    // the model is what they had while choosing, not what they had after.
    expect(last.input.stmClock).toBe(180);
    expect(last.input.stmRating).toBe(1500);
  });

  it("puts the opponent's clock on the opponent side", async () => {
    const game = parsePgn(PGN);
    const reviewed = await reviewGame(game, true, fakeAnalyser([50]));
    // At white's ply 3, black had 2:55 left.
    expect(reviewed.positions[reviewed.positions.length - 1].input.oppClock).toBe(175);
  });

  it("carries the initial clock as the tax reference", async () => {
    const game = parsePgn(PGN);
    expect((await reviewGame(game, true, fakeAnalyser([50]))).initialClock).toBe(180);
  });

  it("marks a thrown narrow win when a winning narrow position was lost", async () => {
    const game = parsePgn(PGN);
    // Winning (+900) with only one holding move; the next search reports +900 for
    // the opponent, i.e. -900 for us, so the win is gone.
    const reviewed = await reviewGame(game, true, fakeAnalyser([900, 20, 10]));
    expect(reviewed.positions.some((p) => p.wasNarrowWin)).toBe(true);
    expect(reviewed.positions.some((p) => p.threwNarrowWin)).toBe(true);
  });

  it("does not mark a narrow win when the position was wide", async () => {
    const game = parsePgn(PGN);
    // Winning, but four moves hold it — above the k <= 3 bar.
    const reviewed = await reviewGame(game, true, fakeAnalyser([900, 800, 700, 600]));
    expect(reviewed.positions.every((p) => !p.wasNarrowWin)).toBe(true);
    expect(reviewed.positions.every((p) => !p.threwNarrowWin)).toBe(true);
  });

  it("tolerates an empty candidate list from the engine", async () => {
    const game = parsePgn(PGN);
    const reviewed = await reviewGame(game, true, { analyse: async () => [] });
    expect(reviewed.positions).toHaveLength(2);
    expect(reviewed.positions[0].graded.k).toBeNull();
    expect(reviewed.positions[0].wasNarrowWin).toBe(false);
  });

  it("reports progress after each position", async () => {
    const game = parsePgn(PGN);
    const seen: Array<[number, number]> = [];
    await reviewGame(game, true, fakeAnalyser([50]), (done, total) => {
      seen.push([done, total]);
    });
    expect(seen).toEqual([
      [1, 3],
      [2, 3],
      [3, 3],
    ]);
  });

  it("works without a progress callback", async () => {
    const game = parsePgn(PGN);
    await expect(reviewGame(game, true, fakeAnalyser([50]))).resolves.toBeDefined();
  });

  it("analyses every position exactly once", async () => {
    const game = parsePgn(PGN);
    const seen: string[] = [];
    await reviewGame(game, true, {
      analyse: async (fen) => {
        seen.push(fen);
        return [];
      },
    });
    expect(seen).toHaveLength(game.positions.length);
    expect(new Set(seen).size).toBe(seen.length);
  });
});

// A game carrying Lichess's own %eval on every ply, as most rated games do.
const EVAL_PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/seeded1"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%eval 0.20] [%clk 0:03:00] } 1... e5 { [%eval 0.30] [%clk 0:02:58] } 2. Nf3 { [%eval 0.25] [%clk 0:02:55] } 1-0`;

describe("assembleReview seeding from Lichess evals", () => {
  it("grades a position with no search at all, using the PGN eval", () => {
    const game = parsePgn(EVAL_PGN);
    const positions = assembleReview(game, true, [null, null, null]);
    // Plies 1 and 3 are white's; both have evals on themselves and their successor.
    expect(positions.map((p) => p.ply)).toEqual([1, 3]);
  });

  it("reads the seeded eval from the mover's point of view", () => {
    const game = parsePgn(EVAL_PGN);
    // Ply 2 is black's; Lichess wrote +0.30 for White, so black sees -30.
    const asBlack = assembleReview(game, false, [null, null, null]);
    expect(asBlack[0].input.evalCp).toBe(-30);
    const asWhite = assembleReview(game, true, [null, null, null]);
    expect(asWhite[0].input.evalCp).toBe(20);
  });

  it("carries no narrowness for a seeded position", () => {
    // A single eval cannot say how many moves held the win.
    const game = parsePgn(EVAL_PGN);
    const positions = assembleReview(game, true, [null, null, null]);
    expect(positions[0].graded.k).toBeNull();
    expect(positions[0].wasNarrowWin).toBe(false);
  });

  it("prefers the engine search over the seeded eval once it arrives", () => {
    const game = parsePgn(EVAL_PGN);
    const searched: Candidate[] = [{ uci: "e2e4", evalCp: 640, rank: 1 }];
    const positions = assembleReview(game, true, [searched, null, null]);
    expect(positions[0].input.evalCp).toBe(640);
    expect(positions[0].graded.k).not.toBeNull();
  });

  it("omits a position when neither a search nor an eval exists", () => {
    const noEvals = parsePgn(PGN); // PGN has clocks but no %eval
    expect(assembleReview(noEvals, true, [null, null, null])).toEqual([]);
  });
});
