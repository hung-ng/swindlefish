import { describe, expect, it } from "vitest";
import { pairScratchMoves, type ScratchMove } from "./scratchLine";

function move(ply: number): ScratchMove {
  return {
    id: `scratch-${ply}`,
    ply,
    moverIsWhite: ply % 2 === 1,
    uci: ply % 2 === 1 ? "e2e4" : "e7e5",
    san: ply % 2 === 1 ? "e4" : "e5",
    fenBefore: `before-${ply}`,
    fenAfter: `after-${ply}`,
    evaluation: { status: "queued" },
  };
}

describe("pairScratchMoves", () => {
  it("pairs a line that begins in the black column", () => {
    expect(pairScratchMoves([move(36), move(37), move(38)])).toEqual([
      { number: 18, black: move(36) },
      { number: 19, white: move(37), black: move(38) },
    ]);
  });

  it("pairs a line that begins in the white column", () => {
    expect(pairScratchMoves([move(37), move(38)])).toEqual([
      { number: 19, white: move(37), black: move(38) },
    ]);
  });
});
