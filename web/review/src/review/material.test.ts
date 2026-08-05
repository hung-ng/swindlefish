import { describe, expect, it } from "vitest";
import { materialFrom } from "./material";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

describe("materialFrom", () => {
  it("reports nothing captured at the start", () => {
    const material = materialFrom(START);
    expect(material.capturedByWhite).toEqual({ q: 0, r: 0, b: 0, n: 0, p: 0 });
    expect(material.capturedByBlack).toEqual({ q: 0, r: 0, b: 0, n: 0, p: 0 });
    expect(material.advantage).toBe(0);
  });

  it("counts a black pawn White has captured", () => {
    // Black is missing one pawn.
    const fen = "rnbqkbnr/ppppppp1/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
    const material = materialFrom(fen);
    expect(material.capturedByWhite.p).toBe(1);
    expect(material.advantage).toBe(1);
  });

  it("reports a negative advantage when Black is ahead", () => {
    // White is missing a rook.
    const fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/1NBQKBNR w Kkq - 0 1";
    const material = materialFrom(fen);
    expect(material.capturedByBlack.r).toBe(1);
    expect(material.advantage).toBe(-5);
  });

  it("ignores promoted material rather than reporting a negative capture", () => {
    // Black promoted a pawn: nine queens' worth of Black material, eight pawns
    // short. A naive subtraction would report White having captured -1 queens.
    const fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNq w Qkq - 0 1";
    const material = materialFrom(fen);
    expect(material.capturedByWhite.q).toBeGreaterThanOrEqual(0);
    expect(material.capturedByWhite.p).toBeGreaterThanOrEqual(0);
  });
});
