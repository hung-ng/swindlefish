import { describe, expect, it } from "vitest";
import { ENGINE_ID, cacheKey, normaliseFen } from "./cacheKey";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

describe("normaliseFen", () => {
  it("drops the halfmove clock and fullmove number", () => {
    // The same position reached by different move orders differs only in these
    // two counters. Keying on them would miss every transposition.
    expect(normaliseFen(START)).toBe(
      "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -",
    );
  });

  it("keeps side to move, castling rights and en passant", () => {
    const a = normaliseFen("8/8/8/8/8/8/8/K6k w - - 0 1");
    const b = normaliseFen("8/8/8/8/8/8/8/K6k b - - 0 1");
    expect(a).not.toBe(b);

    const castle = normaliseFen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1");
    const noCastle = normaliseFen("r3k2r/8/8/8/8/8/8/R3K2R w - - 0 1");
    expect(castle).not.toBe(noCastle);

    const ep = normaliseFen("8/8/8/3pP3/8/8/8/K6k w - d6 0 1");
    const noEp = normaliseFen("8/8/8/3pP3/8/8/8/K6k w - - 0 1");
    expect(ep).not.toBe(noEp);
  });

  it("tolerates a fen that already lacks the counters", () => {
    expect(normaliseFen("8/8/8/8/8/8/8/K6k w - -")).toBe("8/8/8/8/8/8/8/K6k w - -");
  });
});

describe("cacheKey", () => {
  it("separates entries by multipv width", () => {
    // A multipv-1 result cannot satisfy a caller that needs 20 candidates.
    expect(cacheKey(START, 1)).not.toBe(cacheKey(START, 20));
  });

  it("includes the engine identity so a settings change cannot serve stale entries", () => {
    expect(cacheKey(START, 20)).toContain(ENGINE_ID);
    expect(cacheKey(START, 20)).toContain("/schema2/");
  });

  it("matches across two fens differing only in the counters", () => {
    const later = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 7 34";
    expect(cacheKey(START, 20)).toBe(cacheKey(later, 20));
  });
});

describe("ENGINE_ID", () => {
  it("names the build and the search settings", () => {
    // Depth is part of identity: the narrowness thresholds were measured at 12.
    expect(ENGINE_ID).toBe("sf16-nnue/d12/schema2");
  });
});
