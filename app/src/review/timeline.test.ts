import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { gradeMove } from "./grade";
import { buildTimeline } from "./timeline";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/tl123456"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1800"]
[BlackElo "1700"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:55] } 1... e5 { [%clk 0:02:50] } 2. Nf3 { [%clk 0:02:45] } 1-0`;

describe("buildTimeline", () => {
  const game = parsePgn(PGN);

  it("contains every SAN move in the game, graded or not", () => {
    // Plan 018 §7: all SAN rows exist as soon as the PGN parses; grades fill in
    // later without changing row order.
    const frames = buildTimeline({ game, playerIsWhite: true, reviewed: null });
    expect(frames.map((f) => f.san)).toEqual(["e4", "e5", "Nf3"]);
    expect(frames.every((f) => f.cost === null)).toBe(true);
  });

  it("marks whose move each frame is", () => {
    const frames = buildTimeline({ game, playerIsWhite: true, reviewed: null });
    expect(frames.map((f) => f.isReviewedPlayer)).toEqual([true, false, true]);
  });

  it("reports opponent narrowness as inapplicable, never pending", () => {
    // Plan 018 §8: an opponent move's absent k must not look like analysis that
    // has yet to arrive. It is a permanent, deliberate state.
    const frames = buildTimeline({ game, playerIsWhite: true, reviewed: null });
    expect(frames[1].narrowness).toBe("inapplicable");
    expect(frames[0].narrowness).toBe("pending");
  });

  it("attaches grades by ply, not by position in the reviewed array", () => {
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [
        {
          ply: 3,
          input: {
            evalCp: 40,
            stmRating: 1800,
            oppRating: 1700,
            stmClock: 165,
            oppClock: 170,
          },
          graded: {
            cost: 0.3,
            scoreBefore: 0.5364890876751012,
            scoreAfter: 0.2364890876751012,
            baseLabel: "blunder" as const,
            k: 2,
            candidateCount: 20,
            narrowNote: null,
          },
          classification: {
            label: "blunder" as const,
            symbol: "??" as const,
            pointsLost: 30,
            achievement: false,
          },
          afterEvalCp: 0,
          moverIsWhite: true,
          isReviewedPlayer: true,
          wasNarrowWin: true,
          threwNarrowWin: false,
        },
      ],
    };
    const frames = buildTimeline({ game, playerIsWhite: true, reviewed });
    // `wasNarrowWin` carries `isNarrow`'s winning-position requirement to the
    // view, which `k` alone cannot express.
    expect(frames[2].wasNarrowWin).toBe(true);
    expect(frames[0].wasNarrowWin).toBe(false);
    expect(frames[0].cost).toBeNull();
    expect(frames[2].cost).toBe(0.3);
    expect(frames[2].classification?.label).toBe("blunder");
    expect(frames[2].narrowness).toBe("known");
    expect(frames[2].k).toBe(2);
  });

  it("normalizes practical score to the reviewed player on an opponent move", () => {
    // Plan 018 §7, the plan's own "likeliest defect": an opponent's costly move
    // RAISES the reviewed player's score, while its cost is reported against the
    // opponent. Two different conventions on one row.
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [
        {
          ply: 2,
          // Black to move, losing badly: from Black's own view this is negative.
          input: {
            evalCp: -500,
            stmRating: 1700,
            oppRating: 1800,
            stmClock: 170,
            oppClock: 175,
          },
          graded: {
            // Black's own score falls across their blunder, which is what makes
            // White's rise on the flipped row below.
            cost: 0.4,
            scoreBefore: 0.17823113162305,
            scoreAfter: 0.07823113162305,
            baseLabel: "blunder" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
          },
          classification: {
            label: "blunder" as const,
            symbol: "??" as const,
            pointsLost: 40,
            achievement: false,
          },
          // White to move after Black's blunder, and winning by even more than
          // before — stated from White's side, as the engine reports it.
          afterEvalCp: 900,
          moverIsWhite: false,
          isReviewedPlayer: false,
          wasNarrowWin: false,
          threwNarrowWin: false,
        },
      ],
    };
    const frames = buildTimeline({ game, playerIsWhite: true, reviewed });
    const opponentMove = frames[1];
    // The cost stays the opponent's — it is what *they* gave up.
    expect(opponentMove.cost).toBe(0.4);
    // But the score is White's, and Black being lost is good for White.
    expect(opponentMove.scoreBefore).toBeGreaterThan(0.5);
    // And the opponent's blunder must RAISE White's score across the move, not
    // lower it — the sign error this convention exists to prevent.
    expect(opponentMove.scoreAfter).toBeGreaterThan(opponentMove.scoreBefore!);
    // The engine reading carries the same two conventions as the practical one:
    // stated for White, and rising across the opponent's blunder. `afterEvalCp`
    // is the opponent's view, so a missing negation would invert this pair.
    expect(opponentMove.engineBefore).toBeGreaterThan(0.5);
    expect(opponentMove.engineAfter).toBeGreaterThan(opponentMove.engineBefore!);
  });
});

describe("decided endings", () => {
  const mated = `[Event "G"]
[Site "https://lichess.org/mate1"]
[White "Alice"]
[Black "bob"]
[Result "0-1"]
[TimeControl "180+0"]

1. f3 { [%clk 0:02:58] } 1... e5 { [%clk 0:02:57] } 2. g4 { [%clk 0:02:55] } 2... Qh4# { [%clk 0:02:54] } 0-1`;

  it("states the outcome on the final frame of a checkmate", () => {
    // The defect this fixes: the rail substituted decidedScore while the
    // completed-game arc reads frame.scoreAfter, so the two disagreed at mate.
    const game = parsePgn(mated);
    const frames = buildTimeline({ game, playerIsWhite: false, reviewed: null });
    const last = frames[frames.length - 1];
    expect(last.scoreAfter).toBe(1);
    expect(last.engineAfter).toBe(1);
  });

  it("states the same outcome from the loser's side", () => {
    const game = parsePgn(mated);
    const frames = buildTimeline({ game, playerIsWhite: true, reviewed: null });
    const last = frames[frames.length - 1];
    expect(last.scoreAfter).toBe(0);
  });

  it("decides only the final frame, never earlier ones", () => {
    const game = parsePgn(mated);
    const frames = buildTimeline({ game, playerIsWhite: false, reviewed: null });
    expect(frames[0].scoreAfter).toBeNull();
  });

  it("keeps the evaluation on a resignation", () => {
    // DivergenceBar.ts:41 — the evaluation a game was given up at is the
    // evidence behind the "still playable" verdict. Snapping the bar to zero
    // would contradict the text beneath it.
    const resigned = `[Event "G"]
[Site "https://lichess.org/res1"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:58] } 1-0`;
    const frames = buildTimeline({
      game: parsePgn(resigned),
      playerIsWhite: false,
      reviewed: null,
    });
    expect(frames[frames.length - 1].scoreAfter).toBeNull();
  });
});

describe("time spent", () => {
  const inc = `[Event "G"]
[Site "https://lichess.org/spent1"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "180+2"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:57] } 1-0`;

  it("adds the increment back when computing time spent", () => {
    // White began on 180 and shows 180 after moving, so with +2 they spent 2s.
    const frames = buildTimeline({
      game: parsePgn(inc),
      playerIsWhite: true,
      reviewed: null,
    });
    expect(frames[0].secondsSpent).toBe(2);
    expect(frames[1].secondsSpent).toBe(5);
  });

  it("computes time spent for a bare numeric TimeControl", () => {
    const noIncrement = `[Event "G"]
[Site "https://www.chess.com/game/live/spent-bare"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "600"]

1. e4 { [%clk 0:09:55] } 1... e5 { [%clk 0:09:53] } 1-0`;
    const frames = buildTimeline({
      game: parsePgn(noIncrement),
      playerIsWhite: true,
      reviewed: null,
    });

    expect(frames[0].secondsSpent).toBe(5);
    expect(frames[1].secondsSpent).toBe(7);
  });

  it("reports null when the increment is unknown", () => {
    const noTc = `[Event "G"]
[Site "https://lichess.org/spent2"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]

1. e4 { [%clk 0:03:00] } 1-0`;
    const frames = buildTimeline({
      game: parsePgn(noTc),
      playerIsWhite: true,
      reviewed: null,
    });
    expect(frames[0].secondsSpent).toBeNull();
  });

  it("treats a pre-increment cached game as unknown instead of producing NaN", () => {
    const legacy = {
      ...parsePgn(inc),
      increment: undefined as unknown as number,
    };
    const frames = buildTimeline({
      game: legacy,
      playerIsWhite: true,
      reviewed: null,
    });

    expect(frames[0].secondsSpent).toBeNull();
  });

  it("states the bounded after-score when a capture removes mating material", () => {
    // The mover's queen captures Black's last piece, leaving K+Q vs K. Black
    // cannot mate from there, so the mover's after-score is floored at 0.5 and
    // Black's row can never read as an advantage.
    //
    // Reconstructing this as `scoreBefore - cost` cannot recover it: cost is
    // floored at zero by `gradeMove`, so a bound that *raises* the score is lost
    // in the subtraction. The frame must carry the graded after-score itself.
    const capture = `[Event "G"]
[Site "https://lichess.org/qcap01"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1600"]
[BlackElo "1600"]
[TimeControl "180+0"]

1. e4 { [%clk 0:00:02] } 1-0`;
    const captureGame = parsePgn(capture);
    const before = {
      evalCp: 10000,
      isMate: true,
      stmRating: 1600,
      oppRating: 1600,
      stmClock: 2,
      oppClock: 60,
      fen: "7k/7r/8/8/8/8/Q7/K7 w - - 0 1",
      side: "w" as const,
    };
    const graded = gradeMove({
      before,
      afterEvalCp: -10000,
      afterIsMate: true,
      afterFen: "7k/7Q/8/8/8/8/8/K7 b - - 0 1",
      candidates: [],
    });
    const reviewed = {
      id: captureGame.id,
      initialClock: captureGame.initialClock,
      result: "win" as const,
      positions: [
        {
          ply: 1,
          input: before,
          graded,
          classification: {
            label: graded.baseLabel,
            symbol: null,
            pointsLost: Math.round(graded.cost * 100),
            achievement: false,
          },
          afterEvalCp: -10000,
          moverIsWhite: true,
          isReviewedPlayer: true,
          wasNarrowWin: false,
          threwNarrowWin: false,
        },
      ],
    };

    const white = buildTimeline({ game: captureGame, playerIsWhite: true, reviewed });
    expect(white[0].scoreAfter).toBeCloseTo(0.5, 6);

    // Read from Black's side the same position must not show an advantage.
    const black = buildTimeline({ game: captureGame, playerIsWhite: false, reviewed });
    expect(black[0].scoreAfter).toBeLessThanOrEqual(0.5);
  });

  it("clamps to zero rather than reporting negative thinking time", () => {
    // Clock tags round, so a fast move can compute below zero.
    const fast = `[Event "G"]
[Site "https://lichess.org/spent3"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "180+5"]

1. e4 { [%clk 0:03:06] } 1-0`;
    const frames = buildTimeline({
      game: parsePgn(fast),
      playerIsWhite: true,
      reviewed: null,
    });
    expect(frames[0].secondsSpent).toBe(0);
  });
});
