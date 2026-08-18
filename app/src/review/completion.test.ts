import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { isReviewComplete } from "./completion";
import type { ReviewedPosition } from "./verdict";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/comp1234"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1800"]
[BlackElo "1700"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:55] } 1... e5 { [%clk 0:02:50] } 2. Nf3 { [%clk 0:02:45] } 1-0`;

function row(ply: number, isReviewedPlayer: boolean): ReviewedPosition {
  return {
    ply,
    input: { evalCp: 0, stmRating: 1800, oppRating: 1700, stmClock: 90, oppClock: 90 },
    graded: {
      cost: 0,
      scoreBefore: 0.5,
      scoreAfter: 0.5,
      baseLabel: "good" as const,
      k: 1,
      candidateCount: 20,
      narrowNote: null,
    },
    classification: {
      label: "good" as const,
      symbol: null,
      pointsLost: 0,
      achievement: false,
    },
    afterEvalCp: 0,
    moverIsWhite: isReviewedPlayer,
    isReviewedPlayer,
    wasNarrowWin: false,
    threwNarrowWin: false,
  };
}

describe("isReviewComplete", () => {
  const game = parsePgn(PGN);
  // White moved at plies 1 and 3.

  it("is false when a reviewed-player ply is missing", () => {
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [row(1, true)],
    };
    expect(isReviewComplete(game, reviewed, true)).toBe(false);
  });

  it("rejects the right COUNT of the wrong plies", () => {
    // Plan 018 §5.3: the old gate compared counts, so two rows passed a two-ply
    // requirement even when one of them was the opponent's.
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [row(1, true), row(2, false)],
    };
    expect(isReviewComplete(game, reviewed, true)).toBe(false);
  });

  it("is true when every reviewed-player ply is present and graded", () => {
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [row(1, true), row(2, false), row(3, true)],
    };
    expect(isReviewComplete(game, reviewed, true)).toBe(true);
  });

  it("rejects a seeded row until full candidate evidence arrives", () => {
    const pending = row(1, true);
    pending.graded.k = null;
    pending.graded.candidateCount = 0;
    pending.classification = null;
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [pending, row(3, true)],
    };

    expect(isReviewComplete(game, reviewed, true)).toBe(false);
  });

  it("rejects a seeded negative label whose narrowness evidence is pending", () => {
    const pending = row(1, true);
    pending.graded.k = null;
    pending.graded.candidateCount = 0;
    pending.classification = {
      label: "mistake",
      symbol: "?",
      pointsLost: 15,
      achievement: false,
    };
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [pending, row(3, true)],
    };

    expect(isReviewComplete(game, reviewed, true)).toBe(false);
  });

  it("does not require the opponent's moves to be graded", () => {
    // Opponent grades are context; gating on both sides would only lengthen the
    // time to a usable report (018 §5.3).
    const reviewed = {
      id: game.id,
      initialClock: game.initialClock,
      result: "win" as const,
      positions: [row(1, true), row(3, true)],
    };
    expect(isReviewComplete(game, reviewed, true)).toBe(true);
  });

  it("is false before any analysis exists", () => {
    expect(isReviewComplete(game, null, true)).toBe(false);
  });
});
