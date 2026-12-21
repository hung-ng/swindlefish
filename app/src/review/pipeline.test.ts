import { describe, expect, it, vi } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { parsePgn } from "../lichess/pgn";
import { assembleReview, reviewGame, stateEval, type Analyser } from "./pipeline";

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
  const candidates: Candidate[] = evals.map((evalCp, index) => ({ uci: `m${index}`, pv: [`m${index}`], evalCp, isMate: false, rank: index + 1,
  }));
  return { analyse: async () => candidates };
}

describe("grading both sides", () => {
  const game = parsePgn(PGN);
  const analyses = [
    [{ uci: "e2e4", pv: ["e2e4"], evalCp: 20, isMate: false, rank: 1 }],
    [{ uci: "e7e5", pv: ["e7e5"], evalCp: 15, isMate: false, rank: 1 }],
    [{ uci: "g1f3", pv: ["g1f3"], evalCp: 25, isMate: false, rank: 1 }],
    [{ uci: "b8c6", pv: ["b8c6"], evalCp: 30, isMate: false, rank: 1 }],
  ];

  it("grades the opponent's moves for cost and label", () => {
    // Plan 018 §5.4: the opponent's evaluations are already computed — they are
    // the "after" side of the reviewed player's moves. Grading both sides retains
    // a value rather than computing a new one.
    const positions = assembleReview(game, true, analyses);
    expect(positions.map((p) => p.ply)).toContain(2);
    const opponentMove = positions.find((p) => p.ply === 2);
    expect(opponentMove?.graded.cost).toBeTypeOf("number");
    expect(opponentMove?.classification?.label).toBeTypeOf("string");
  });

  it("never gives an opponent move a k", () => {
    // Narrowness needs the candidate list, which opponent plies are not searched
    // for. It stays reviewed-player-only at unchanged settings (018 §5.4).
    const positions = assembleReview(game, true, analyses);
    expect(positions.find((p) => p.ply === 2)?.graded.k).toBeNull();
  });

  it("records whose move each row is", () => {
    const positions = assembleReview(game, true, analyses);
    expect(positions.find((p) => p.ply === 1)?.isReviewedPlayer).toBe(true);
    expect(positions.find((p) => p.ply === 2)?.isReviewedPlayer).toBe(false);
    expect(positions.find((p) => p.ply === 2)?.moverIsWhite).toBe(false);
  });

  it("carries each mover's FEN and colour into the model input", () => {
    const positions = assembleReview(game, true, analyses);

    expect(positions[0].input.fen).toBe(game.positions[0].fen);
    expect(positions[0].input.side).toBe("w");
    expect(positions[1].input.fen).toBe(game.positions[1].fen);
    expect(positions[1].input.side).toBe("b");
  });

  it("states an opponent row's clocks from the opponent's own side", () => {
    // Mover-relative, so an opponent row reports what *they* had and gave up.
    const positions = assembleReview(game, true, analyses);
    const opponentMove = positions.find((p) => p.ply === 2);
    expect(opponentMove?.input.stmRating).toBe(1500);
    expect(opponentMove?.input.stmClock).toBe(game.positions[1].blackClock);
  });
});

describe("the final move", () => {
  it.each(["v2", "v3.4", "v4", "v5", "v6", "v6.1"])(
    "gives the mating player a full point under %s, even in time trouble",
    async (curve) => {
      vi.resetModules();
      vi.stubEnv("VITE_SWINDLEFISH_CURVE", curve);
      try {
        const { prepareCurve } = await import("../model/winprob");
        const { assembleReview } = await import("./pipeline");
        await prepareCurve();
        const game = parsePgn(`[WhiteElo "1200"]
[BlackElo "1200"]
[Result "0-1"]
[TimeControl "60+0"]

1. f3 { [%clk 0:01:00] } e5 { [%clk 0:00:02] }
2. g4 { [%clk 0:00:59] } Qh4# { [%clk 0:00:01] } 0-1`);
        const lines = [15, 60, -70, 10000].map((evalCp, i) => {
          const uci = game.positions[i].uci;
          return [{ uci, pv: [uci], evalCp, isMate: i === 3, mateMoves: i === 3 ? 1 : undefined, rank: 1 }];
        });
        const last = assembleReview(game, false, [...lines, []]).at(-1)!;
        expect(last.graded.scoreAfter).toBe(1);
        expect(last.graded.cost).toBe(0);
        expect(last.afterForecast?.score).toBe(0);
        expect(last.classification?.pointsLost).toBe(0);
      } finally {
        vi.unstubAllEnvs();
        vi.resetModules();
      }
    },
  );

  it("never grades a checkmating move as a throw when the terminal search has no legal moves", () => {
    const checkmate = parsePgn(`[Event "Checkmate"]
[Site "https://lichess.org/mate1234"]
[White "Alice"]
[Black "bob"]
[Result "0-1"]
[WhiteElo "1800"]
[BlackElo "1800"]
[TimeControl "180+0"]

1. f3 e5 2. g4 Qh4# 0-1`);
    const analyses = [
      [{ uci: "f2f3", pv: ["f2f3"], evalCp: 0, isMate: false, rank: 1 }],
      [{ uci: "e7e5", pv: ["e7e5"], evalCp: 0, isMate: false, rank: 1 }],
      [{ uci: "g2g4", pv: ["g2g4"], evalCp: 0, isMate: false, rank: 1 }],
      [{ uci: "d8h4", pv: ["d8h4"], evalCp: 900, isMate: false, rank: 1 }],
      [],
    ];

    const positions = assembleReview(checkmate, false, analyses);
    const matingMove = positions.find((position) => position.ply === 4);

    expect(matingMove?.graded.cost).toBe(0);
    expect(matingMove?.graded.baseLabel).toBe("good");
  });

  it("grades a losing final move as costly, not cheap", () => {
    // Plan 018 §7.1: `afterEvalCp = -input.evalCp` makes scoreAfter equal
    // scoreBefore and the cost identically zero, so every game's last reviewed
    // move was reported "cheap" whatever it was — including a losing blunder.
    const game = parsePgn(PGN);
    // One search per board state: three plies, so four states. The last entry is
    // the position the final move produced, catastrophic for the side to move.
    const analyses = [
      [{ uci: "e2e4", pv: ["e2e4"], evalCp: 20, isMate: false, rank: 1 }],
      [{ uci: "e7e5", pv: ["e7e5"], evalCp: 20, isMate: false, rank: 1 }],
      [{ uci: "g1f3", pv: ["g1f3"], evalCp: 20, isMate: false, rank: 1 }],
      [{ uci: "b8c6", pv: ["b8c6"], evalCp: 900, isMate: false, rank: 1 }],
    ];
    const positions = assembleReview(game, true, analyses);
    const last = positions[positions.length - 1];
    expect(last.ply).toBe(3);
    expect(last.graded.cost).toBeGreaterThan(0);
    expect(last.graded.baseLabel).not.toBe("good");
  });

  it("omits the final ply rather than grading it against a fabricated successor", () => {
    // The honest intermediate state: with no search of the state the last move
    // produced there is nothing to grade against, and `-input.evalCp` made the
    // cost identically zero. Absent beats wrong (018 §7.1).
    const game = parsePgn(PGN);
    const analyses = [
      [{ uci: "e2e4", pv: ["e2e4"], evalCp: 20, isMate: false, rank: 1 }],
      [{ uci: "e7e5", pv: ["e7e5"], evalCp: 20, isMate: false, rank: 1 }],
      [{ uci: "g1f3", pv: ["g1f3"], evalCp: 20, isMate: false, rank: 1 }],
    ];
    const positions = assembleReview(game, true, analyses);
    expect(positions.some((p) => p.ply === 3)).toBe(false);
  });
});

describe("evaluation point of view", () => {
  // Plan 018 §7: a fixture with a known sign is the cheapest guard against
  // flipping every reading by one ply. +300 for White must read +300 when White
  // is to move and -300 when Black is to move.
  const WHITE_WINNING_PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/sign1234"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1800"]
[BlackElo "1800"]
[TimeControl "180+0"]

1. e4 { [%eval 3.00] [%clk 0:02:55] } 1... e5 { [%eval 3.00] [%clk 0:02:55] } 2. Nf3 { [%eval 3.00] [%clk 0:02:50] } 1-0`;

  it("reads a White-winning position as positive at a White-to-move state", () => {
    const game = parsePgn(WHITE_WINNING_PGN);
    // State 2 is after 1... e5, so White is to move: +300 in White's view is
    // +300 in the side-to-move view.
    expect(stateEval(game, 2)).toBe(300);
  });

  it("reads the same position as negative at a Black-to-move state", () => {
    const game = parsePgn(WHITE_WINNING_PGN);
    // State 1 is after 1. e4, so Black is to move: +300 for White is -300 for
    // the side to move.
    expect(stateEval(game, 1)).toBe(-300);
  });
});

describe("reviewGame", () => {
  it("grades every ply, marking which are the requested player's", async () => {
    // 018 §5.4: both sides are graded now. Which player is being reviewed shows
    // in `isReviewedPlayer`, not in which rows exist — white moved at 1 and 3.
    const game = parsePgn(PGN);
    const reviewed = await reviewGame(game, true, fakeAnalyser([50, 40, 30]));
    expect(reviewed.positions.map((p) => p.ply)).toEqual([1, 2, 3]);
    expect(reviewed.positions.filter((p) => p.isReviewedPlayer).map((p) => p.ply)).toEqual(
      [1, 3],
    );
  });

  it("marks black's moves as the reviewed player's when asked", async () => {
    const game = parsePgn(PGN);
    const reviewed = await reviewGame(game, false, fakeAnalyser([50, 40, 30]));
    expect(reviewed.positions.filter((p) => p.isReviewedPlayer).map((p) => p.ply)).toEqual(
      [2],
    );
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

  it("excludes a partial clock trace from the account clock average", async () => {
    const game = parsePgn(PGN.replace("{ [%clk 0:02:55] }", ""));
    expect(game.clockTagged).toBe(false);
    const reviewed = await reviewGame(game, true, fakeAnalyser([50]));
    expect(reviewed.initialClock).toBeNull();
    expect(reviewed.positions).toHaveLength(3);
  });

  it("carries the initial clock as the tax reference", async () => {
    const game = parsePgn(PGN);
    expect((await reviewGame(game, true, fakeAnalyser([50]))).initialClock).toBe(180);
  });

  it("carries the reviewed side's actual berserk clock as the tax reference", async () => {
    const game = parsePgn(`[Event "Berserk"]
[Site "https://lichess.org/berserk1"]
[White "alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[WhiteBerserk "true"]
[TimeControl "300+0"]

1. e4 { [%clk 0:02:25] } e5 { [%clk 0:04:55] } 1-0`);

    expect((await reviewGame(game, true, fakeAnalyser([50]))).initialClock).toBe(150);
    expect((await reviewGame(game, false, fakeAnalyser([50]))).initialClock).toBe(300);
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
    // Both sides are graded, so all three plies appear (018 §5.4).
    expect(reviewed.positions).toHaveLength(3);
    expect(reviewed.positions[0].graded.k).toBeNull();
    expect(reviewed.positions[0].wasNarrowWin).toBe(false);
  });

  it("reports progress after each position", async () => {
    const game = parsePgn(PGN);
    const seen: Array<[number, number]> = [];
    await reviewGame(game, true, fakeAnalyser([50]), (done, total) => {
      seen.push([done, total]);
    });
    // One search per board *state*: three plies means four states, the last
    // being the position the final move produced (018 §7).
    expect(seen).toEqual([
      [1, 4],
      [2, 4],
      [3, 4],
      [4, 4],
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
    // Every state, including the one after the last move (018 §7).
    expect(seen).toHaveLength(game.positions.length + 1);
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
    // Ply 1 is played from state 0 — the initial position, which no annotation
    // describes (018 §7) — so it cannot be seeded. Plies 2 and 3 both have an
    // eval on either side of them, and both sides are graded now (018 §5.4).
    expect(positions.map((p) => p.ply)).toEqual([2, 3]);
  });

  it("reads the seeded eval from the mover's point of view", () => {
    // 018 §7: an eval describes the state its move *produced*, so the reading for
    // a ply comes from the annotation on the ply before it. Ply 2 is black's and
    // is played from the state after 1. e4, which Lichess wrote as +0.20 for
    // White — black to move there sees -20.
    const game = parsePgn(EVAL_PGN);
    const asBlack = assembleReview(game, false, [null, null, null]);
    expect(asBlack[0].input.evalCp).toBe(-20);
    // White's ply 3 is played from the state after 1... e5, +0.30 for White with
    // White to move.
    const asWhite = assembleReview(game, true, [null, null, null]);
    expect(asWhite[asWhite.length - 1].input.evalCp).toBe(30);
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
    const searched: Candidate[] = [
      { uci: "e2e4", pv: ["e2e4"], evalCp: 640, isMate: false, rank: 1 },
    ];
    const positions = assembleReview(game, true, [searched, null, null]);
    expect(positions[0].input.evalCp).toBe(640);
    expect(positions[0].graded.k).not.toBeNull();
  });

  it("omits a position when neither a search nor an eval exists", () => {
    const noEvals = parsePgn(PGN); // PGN has clocks but no %eval
    expect(assembleReview(noEvals, true, [null, null, null])).toEqual([]);
  });
});
