import { describe, expect, it } from "vitest";
import type { MoveFrame } from "./timeline";
import { isNotable, nextNotable, previousNotable } from "./notable";

function frame(overrides: Partial<MoveFrame> & { ply: number }): MoveFrame {
  return {
    san: "e4",
    uci: "e2e4",
    moverIsWhite: true,
    isReviewedPlayer: true,
    fenBefore: "",
    fenAfter: "",
    whiteClockBefore: null,
    blackClockBefore: null,
    whiteClockAfter: null,
    blackClockAfter: null,
    secondsSpent: null,
    scoreBefore: null,
    scoreAfter: null,
    engineBefore: null,
    engineAfter: null,
    cost: null,
    label: null,
    k: null,
    candidateCount: null,
    narrowness: "pending",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
    ...overrides,
  };
}

describe("isNotable", () => {
  it("stops on the reviewed player's costly, decisive, and narrow moves", () => {
    expect(isNotable(frame({ ply: 1, label: "costly" }))).toBe(true);
    expect(isNotable(frame({ ply: 2, label: "decisive" }))).toBe(true);
    expect(
      isNotable(
        frame({
          ply: 3,
          label: "cheap",
          k: 2,
          narrowness: "known",
          wasNarrowWin: true,
        }),
      ),
    ).toBe(true);
  });

  it("skips ungraded and cheap non-narrow moves", () => {
    expect(isNotable(frame({ ply: 1 }))).toBe(false);
    expect(
      isNotable(frame({ ply: 2, label: "cheap", k: 12, narrowness: "known" })),
    ).toBe(false);
  });

  it("does not treat a quiet position as a turning point", () => {
    // Regression: `countWinPreserving` is 0 whenever nobody is winning, so a
    // bare `k <= NARROW_MAX_K` test made every cheap opening move notable.
    expect(
      isNotable(
        frame({
          ply: 4,
          label: "cheap",
          k: 0,
          candidateCount: 20,
          narrowness: "known",
          wasNarrowWin: false,
        }),
      ),
    ).toBe(false);
  });

  it("stops on a decisive opponent move but not a merely costly one", () => {
    // Plan 018 §5.1: where the game turned is worth reaching whoever caused it.
    // Stopping on costly opponent moves too would roughly double the stops and
    // bury the reviewed player's own turning points.
    const decisive = frame({
      ply: 4,
      isReviewedPlayer: false,
      narrowness: "inapplicable",
      label: "decisive",
    });
    const costly = frame({
      ply: 5,
      isReviewedPlayer: false,
      narrowness: "inapplicable",
      label: "costly",
    });
    expect(isNotable(decisive)).toBe(true);
    expect(isNotable(costly)).toBe(false);
  });
});

describe("traversal", () => {
  const frames = [
    frame({ ply: 1, label: "cheap" }),
    frame({ ply: 2, label: "costly" }),
    frame({ ply: 3, label: "cheap" }),
    frame({ ply: 4, label: "decisive" }),
  ];

  it("finds the next notable ply after the current one", () => {
    expect(nextNotable(frames, 1)).toBe(2);
    expect(nextNotable(frames, 2)).toBe(4);
  });

  it("returns null at the last notable ply", () => {
    expect(nextNotable(frames, 4)).toBeNull();
  });

  it("finds the previous notable ply", () => {
    expect(previousNotable(frames, 4)).toBe(2);
    expect(previousNotable(frames, 2)).toBeNull();
  });

  it("starts from the beginning when nothing is selected", () => {
    expect(nextNotable(frames, null)).toBe(2);
  });
});
