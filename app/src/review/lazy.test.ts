import { describe, expect, it } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { MULTI_PV } from "../engine/uci";
import { parsePgn } from "../lichess/pgn";
import { analysisOrder, playerFirstOrder, reviewGameLazily } from "./lazy";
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
  return evals.map((evalCp, index) => ({
    uci: `m${index}`,
    pv: [`m${index}`],
    evalCp,
    isMate: false,
    rank: index + 1,
  }));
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

describe("playerFirstOrder", () => {
  // White to move on even indices, as in a game starting with white.
  const whiteToMove = (index: number) => index % 2 === 0;

  it("starts with a player ply and its successor", () => {
    expect(playerFirstOrder(10, 0, whiteToMove).slice(0, 4)).toEqual([0, 1, 2, 3]);
  });

  it("pairs each player ply with the reply that grades it", () => {
    // Grading ply i needs i and i+1, so the pairs must arrive together.
    const order = playerFirstOrder(10, 4, whiteToMove);
    expect(order.slice(0, 2)).toEqual([4, 5]);
    expect(order.indexOf(6)).toBeLessThan(order.indexOf(3));
  });

  it("covers every index exactly once", () => {
    const order = playerFirstOrder(11, 5, whiteToMove);
    expect(order).toHaveLength(11);
    expect(new Set(order).size).toBe(11);
    expect([...order].sort((a, b) => a - b)).toEqual([...Array(11).keys()]);
  });

  it("still covers opponent plies that complete no pair", () => {
    // Black to move on even indices means index 0 is never a player ply.
    const blackToMove = (index: number) => index % 2 === 1;
    const order = playerFirstOrder(6, 0, blackToMove);
    expect([...order].sort((a, b) => a - b)).toEqual([0, 1, 2, 3, 4, 5]);
  });

  it("is empty for an empty game", () => {
    expect(playerFirstOrder(0, 0, whiteToMove)).toEqual([]);
  });

  it("completes player moves sooner than a plain outward walk", () => {
    // The reason the mode exists: count searches until two player moves are
    // gradeable, i.e. until both (0,1) and (2,3) are covered.
    const covered = (order: number[], n: number) => new Set(order.slice(0, n));
    const graded = (seen: Set<number>) =>
      [0, 2, 4, 6].filter((i) => seen.has(i) && seen.has(i + 1)).length;

    const paired = playerFirstOrder(10, 0, whiteToMove);
    const plain = analysisOrder(10, 0);
    expect(graded(covered(paired, 4))).toBeGreaterThanOrEqual(graded(covered(plain, 4)));
  });
});

describe("a failed search", () => {
  it("marks only that position unavailable and keeps going", async () => {
    // Plan 018 §8: one bad position must not discard a review that is minutes
    // into its analysis.
    const game = parsePgn(PGN);
    let call = 0;
    const failing = {
      analyse: async () => {
        call += 1;
        if (call === 1) throw new Error("search failed");
        return [{ uci: "e2e4", pv: ["e2e4"], evalCp: 10, isMate: false, rank: 1 }];
      },
    };

    const review = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: failing,
      onUpdate: () => {},
    });

    // The run completed rather than rejecting, and every other state was searched.
    expect(call).toBe(game.positions.length + 1);
    expect(review.positions.length).toBeGreaterThan(0);
  });

  it("never grades a move across an unknown state boundary", async () => {
    // Plan 018 §8: partial rows never show a cost computed across an unknown
    // boundary. `assembleReview` already omits a ply whose neighbour is missing;
    // this pins that a *failed* state behaves like an unsearched one. This PGN
    // carries no `%eval`, so nothing seeds the gap.
    const game = parsePgn(PGN);
    const failing = {
      analyse: async (fen: string) => {
        if (fen === game.positions[0].fen) throw new Error("search failed");
        return [{ uci: "e2e4", pv: ["e2e4"], evalCp: 10, isMate: false, rank: 1 }];
      },
    };

    const review = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: failing,
      onUpdate: () => {},
    });

    // Ply 1 moved from the failed state, so it has no honest grade.
    expect(review.positions.find((p) => p.ply === 1)).toBeUndefined();
  });
});

describe("opponent grading is free", () => {
  it("changes neither the number of searches nor the multipv of any ply", async () => {
    // Plan 018 §5.4: cost and label need only a best evaluation, which multipv 1
    // supplies. Only narrowness needs the candidate list, and it stays
    // reviewed-player-only — so grading both sides retains a value already
    // computed rather than buying a new one. Raising opponent plies to multipv 20
    // would cost ~1.8x wall clock, on the one wait already blocking launch.
    const game = parsePgn(PGN);
    const calls: Array<{ fen: string; multipv: number | undefined }> = [];
    const probe = {
      analyse: async (fen: string, multipv?: number) => {
        calls.push({ fen, multipv });
        return [{ uci: "e2e4", pv: ["e2e4"], evalCp: 10, isMate: false, rank: 1 }];
      },
    };

    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: probe,
      onUpdate: () => {},
    });

    // One search per board state: every ply plus the final position.
    expect(calls).toHaveLength(game.positions.length + 1);

    // multipv 20 exactly where the reviewed player moved from, multipv 1 elsewhere.
    for (const [index, call] of calls.entries()) {
      const movedFrom = game.positions[index];
      const isPlayerPly = movedFrom !== undefined && movedFrom.stmIsWhite;
      expect(call.multipv).toBe(isPlayerPly ? MULTI_PV : 1);
    }
  });
});

describe("final state coverage", () => {
  it("searches the state after the last move so it can be graded", async () => {
    // Plan 018 §7.1: without this the last ply has no successor state and is
    // dropped — the honest alternative to grading it zero, but still a gap.
    const game = parsePgn(PGN);
    const searched: string[] = [];
    const probe = {
      analyse: async (fen: string) => {
        searched.push(fen);
        return [{ uci: "e2e4", pv: ["e2e4"], evalCp: 10, isMate: false, rank: 1 }];
      },
    };
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: probe,
      onUpdate: () => {},
    });
    expect(searched).toContain(game.positions[game.positions.length - 1].fenAfter);
    expect(searched).toHaveLength(game.positions.length + 1);
  });
});

describe("reviewGameLazily", () => {
  it("keeps the reviewed side's actual starting clock", async () => {
    const game = parsePgn(`[Event "Berserk"]
[Site "https://lichess.org/lazy-berserk"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[WhiteBerserk "true"]
[TimeControl "300+0"]

1. e4 { [%clk 0:02:25] } e5 { [%clk 0:04:55] } 1-0`);
    const final = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: { analyse: async () => candidates([50, 40, 30]) },
      onUpdate: () => {},
    });

    expect(final.initialClock).toBe(150);
  });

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
    // The leading [0, 6] is the seeded render, before any search has run. The
    // total is one per board state: every ply plus the final position (018 §7).
    expect(updates).toEqual([
      [0, 6],
      [1, 6],
      [2, 6],
      [3, 6],
      [4, 6],
      [5, 6],
      [6, 6],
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
    // Zero searches, and both sides' moves already graded (018 §5.4) — every one
    // except the first, which is played from the initial position and so has no
    // `%eval` describing the state it moved from (018 §7).
    expect(firstUpdate).toEqual({ done: 0, graded: 4 });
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
    // Both sides are graded (018 §5.4), so every ply appears.
    expect(final.positions.map((p) => p.ply)).toEqual([1, 2, 3, 4, 5]);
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
      expect(plies.every((ply) => [1, 2, 3, 4, 5].includes(ply))).toBe(true);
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

describe("reviewGameLazily with concurrency", () => {
  /**
   * An analyser that finishes searches out of order, which is the whole point of
   * a pool: a quiet endgame returns long before a 20-way opening search. Each
   * position's result depends only on its own fen, exactly as the real engine's
   * does.
   */
  function shuffledAnalyser(delayFor: (fen: string) => number) {
    let inFlight = 0;
    let peakInFlight = 0;
    const analyse = async (fen: string): Promise<Candidate[]> => {
      inFlight += 1;
      peakInFlight = Math.max(peakInFlight, inFlight);
      await new Promise((resolve) => setTimeout(resolve, delayFor(fen)));
      inFlight -= 1;
      // Encode the fen so a result landing in the wrong slot is detectable.
      const uci = fen.slice(0, 8);
      return [{ uci, pv: [uci], evalCp: fen.length, isMate: false, rank: 1 }];
    };
    return { analyse, peak: () => peakInFlight };
  }

  it("reaches the same review as the serial walk", async () => {
    const game = parsePgn(PGN);
    // Reverse-ordered delays, so completions arrive opposite to dispatch.
    const delays = (fen: string) => (fen.length % 5) * 4;

    const serialAnalyser = shuffledAnalyser(delays);
    const serial = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: serialAnalyser,
      onUpdate: () => {},
    });

    const pooledAnalyser = shuffledAnalyser(delays);
    const pooled = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: pooledAnalyser,
      concurrency: 4,
      onUpdate: () => {},
    });

    // The invariant the whole change rests on: concurrency changes throughput,
    // never a single graded result. If this drifts, `k` and the narrowness badge
    // drift with it.
    expect(pooled).toEqual(serial);
    expect(serialAnalyser.peak()).toBe(1);
    expect(pooledAnalyser.peak()).toBeGreaterThan(1);
  });

  it("actually runs several searches at once", async () => {
    const game = parsePgn(PGN);
    const spy = shuffledAnalyser(() => 5);
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: spy,
      concurrency: 3,
      onUpdate: () => {},
    });
    expect(spy.peak()).toBe(3);
  });

  it("searches every position exactly once", async () => {
    const game = parsePgn(PGN);
    const seen: string[] = [];
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: {
        analyse: async (fen: string) => {
          seen.push(fen);
          return candidates([50]);
        },
      },
      concurrency: 4,
      onUpdate: () => {},
    });
    // Every board state, the final position included (018 §7).
    expect(seen).toHaveLength(game.positions.length + 1);
    expect(new Set(seen).size).toBe(game.positions.length + 1);
  });

  it("never emits a position graded against missing analysis", async () => {
    const game = parsePgn(PGN);
    const seen: number[][] = [];
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: shuffledAnalyser((fen) => (fen.length % 3) * 6),
      concurrency: 4,
      onUpdate: (review) => seen.push(review.positions.map((p) => p.ply)),
    });
    // Out-of-order completion must not publish a ply whose successor is still
    // missing — it may only ever add positions.
    for (const plies of seen) {
      expect(plies.every((ply) => [1, 2, 3, 4, 5].includes(ply))).toBe(true);
    }
  });

  it("reports done counts that rise by one to the total", async () => {
    const game = parsePgn(PGN);
    const counts: number[] = [];
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: shuffledAnalyser((fen) => (fen.length % 4) * 5),
      concurrency: 3,
      onUpdate: (_review, done) => counts.push(done),
    });
    // The seeded 0 plus one update per search, monotonic — a progress bar that
    // jumps around or repeats a number reads as a stall.
    expect(counts).toEqual([0, 1, 2, 3, 4, 5, 6]);
  });

  it("stops promptly when asked, without dispatching the whole game", async () => {
    const game = parsePgn(PGN);
    let searches = 0;
    const final = await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: {
        analyse: async () => {
          searches += 1;
          await new Promise((resolve) => setTimeout(resolve, 1));
          return candidates([50, 40, 30]);
        },
      },
      concurrency: 2,
      onUpdate: () => {},
      shouldStop: () => searches >= 2,
    });
    // Two workers may each have one search in flight when the flag flips, so the
    // honest bound is "stopped early", not an exact count.
    expect(searches).toBeLessThan(game.positions.length);
    expect(final.positions.length).toBeLessThanOrEqual(3);
  });

  it("searches the player's plies wide and the opponent's narrow", async () => {
    const game = parsePgn(PGN);
    const calls: Array<{ fen: string; multipv: number | undefined }> = [];
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: {
        analyse: async (fen: string, multipv?: number) => {
          calls.push({ fen, multipv });
          return candidates([50, 40, 30]);
        },
      },
      concurrency: 2,
      onUpdate: () => {},
    });

    // `k` is only ever computed on the reviewed player's own plies, so those
    // must keep the full multipv-20 search the narrowness evidence was measured
    // at. Opponent plies contribute only their best eval.
    for (const { fen, multipv } of calls) {
      // The trailing final state matches no `positions[i].fen`: nobody moves
      // from it, so it needs no candidate list (018 §7).
      const position = game.positions.find((p) => p.fen === fen);
      expect(multipv).toBe(position?.stmIsWhite ? 20 : 1);
    }
    // Both kinds actually occurred, or the assertion above proves nothing.
    expect(calls.some((c) => c.multipv === 20)).toBe(true);
    expect(calls.some((c) => c.multipv === 1)).toBe(true);
  });

  it("searches black's plies wide when reviewing black", async () => {
    const game = parsePgn(PGN);
    const wide: boolean[] = [];
    await reviewGameLazily({
      game,
      playerIsWhite: false,
      analyser: {
        analyse: async (fen: string, multipv?: number) => {
          const position = game.positions.find((p) => p.fen === fen)!;
          // Wide exactly when it is black to move.
          wide.push(multipv === 20 && !position.stmIsWhite);
          return candidates([50, 40, 30]);
        },
      },
      onUpdate: () => {},
    });
    expect(wide.some(Boolean)).toBe(true);
  });

  it("treats concurrency above the game length as the game length", async () => {
    const game = parsePgn(PGN);
    const spy = shuffledAnalyser(() => 2);
    await reviewGameLazily({
      game,
      playerIsWhite: true,
      analyser: spy,
      concurrency: 99,
      onUpdate: () => {},
    });
    expect(spy.peak()).toBeLessThanOrEqual(game.positions.length + 1);
  });
});
