import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";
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
            label: "decisive" as const,
            k: 2,
            candidateCount: 20,
            narrowNote: null,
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
    expect(frames[2].label).toBe("decisive");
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
            cost: 0.4,
            label: "decisive" as const,
            k: null,
            candidateCount: 0,
            narrowNote: null,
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
