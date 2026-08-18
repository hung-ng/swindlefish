import { describe, expect, it } from "vitest";
import { MULTI_PV, SEARCH_DEPTH, parseInfoLine } from "./uci";

describe("search settings", () => {
  it("are the settings the narrowness evidence was measured at", () => {
    // Plan 013 §6: changing these silently invalidates the k thresholds.
    expect(SEARCH_DEPTH).toBe(12);
    expect(MULTI_PV).toBe(20);
  });
});

describe("parseInfoLine", () => {
  it("reads a centipawn line", () => {
    const line =
      "info depth 12 seldepth 15 multipv 3 score cp 145 nodes 12345 pv e2e4 e7e5 g1f3";
    expect(parseInfoLine(line)).toEqual({
      multipv: 3,
      depth: 12,
      evalCp: 145,
      isMate: false,
      uci: "e2e4",
      pv: ["e2e4", "e7e5", "g1f3"],
    });
  });

  it("keeps the complete principal variation", () => {
    expect(
      parseInfoLine(
        "info depth 12 multipv 2 score cp 34 pv e2e4 e7e5 g1f3 b8c6",
      ),
    ).toEqual({
      multipv: 2,
      depth: 12,
      evalCp: 34,
      isMate: false,
      uci: "e2e4",
      pv: ["e2e4", "e7e5", "g1f3", "b8c6"],
    });
  });

  it("reads a negative centipawn line", () => {
    const line = "info depth 12 multipv 1 score cp -220 pv d2d4";
    expect(parseInfoLine(line)?.evalCp).toBe(-220);
  });

  it("maps mate scores to a large signed centipawn value", () => {
    const line = "info depth 12 multipv 1 score mate 3 pv f3f7";
    expect(parseInfoLine(line)?.evalCp).toBe(10000);
    const losing = "info depth 12 multipv 1 score mate -2 pv h7h8";
    expect(parseInfoLine(losing)?.evalCp).toBe(-10000);
  });

  it("does not mistake the 'pv' inside 'multipv' for the move list", () => {
    // Regression: /\bpv\s/ matches "multipv 3 ...", yielding the multipv number
    // as the move. The pv token must be anchored on whitespace.
    const line = "info depth 12 multipv 3 score cp 10 pv g1f3";
    expect(parseInfoLine(line)?.uci).toBe("g1f3");
  });

  it("defaults multipv to 1 when the engine omits it", () => {
    expect(parseInfoLine("info depth 8 score cp 30 pv e2e4")?.multipv).toBe(1);
  });

  it("ignores lines without a pv", () => {
    expect(parseInfoLine("info depth 12 currmove e2e4 currmovenumber 1")).toBeNull();
  });

  it("ignores lines without a score", () => {
    expect(parseInfoLine("info depth 12 multipv 1 pv e2e4")).toBeNull();
  });

  it("ignores non-info lines", () => {
    expect(parseInfoLine("bestmove e2e4 ponder e7e5")).toBeNull();
    expect(parseInfoLine("readyok")).toBeNull();
    expect(parseInfoLine("info string NNUE evaluation using nn-5af11540bbfe.nnue")).toBeNull();
  });
});

describe("parseInfoLine mate reporting", () => {
  // The score is collapsed to +/-MATE_CP for the curve's eval input, but whether it
  // was a mate is separate information the win-probability model now needs: mate and
  // a ten-pawn deficit clamp to the same eval and score differently (ADR 018).
  it("flags mate scores as mate", () => {
    const info = parseInfoLine("info depth 12 multipv 1 score mate 1 pv e2e4");
    expect(info?.isMate).toBe(true);
    expect(info?.evalCp).toBe(10000);
  });

  it("flags negative mate scores as mate", () => {
    const info = parseInfoLine("info depth 12 multipv 1 score mate -2 pv e2e4");
    expect(info?.isMate).toBe(true);
    expect(info?.evalCp).toBe(-10000);
  });

  it("does not flag centipawn scores", () => {
    const info = parseInfoLine("info depth 12 multipv 1 score cp -450 pv e2e4");
    expect(info?.isMate).toBe(false);
    expect(info?.evalCp).toBe(-450);
  });
});
