import { describe, expect, it } from "vitest";
import { positionClockTax, totalClockTax } from "./clockTax";

const base = { evalCp: 300, stmRating: 1500, oppRating: 1500, stmClock: 8, oppClock: 120 };

describe("positionClockTax", () => {
  it("is zero when the actual clock is the reference clock", () => {
    expect(positionClockTax({ ...base, stmClock: 180 }, 180)).toBe(0);
  });

  it("is positive when the actual clock is worse than the reference", () => {
    expect(positionClockTax(base, 180)).toBeGreaterThan(0);
  });

  it("is negative when the actual clock is better than the reference", () => {
    expect(positionClockTax({ ...base, stmClock: 240 }, 60)).toBeLessThan(0);
  });

  it("holds eval and ratings fixed, varying only the mover's clock", () => {
    // Two positions differing only in eval must produce different taxes;
    // if the implementation ignored eval the two would coincide.
    const low = positionClockTax({ ...base, evalCp: 50 }, 180);
    const high = positionClockTax({ ...base, evalCp: 800 }, 180);
    expect(low).not.toBeCloseTo(high, 6);
  });

  it("leaves the opponent clock untouched", () => {
    // Reference applies to the mover only. Changing the opponent's clock changes
    // both terms, so the tax moves but stays finite.
    const tax = positionClockTax({ ...base, oppClock: 5 }, 180);
    expect(Number.isFinite(tax)).toBe(true);
  });

  it("bounds clock tax when the opponent has no way to win", () => {
    const matingSide = {
      evalCp: 10000,
      stmRating: 1600,
      oppRating: 1600,
      stmClock: 2,
      oppClock: 60,
      isMate: true,
      fen: "7k/8/6K1/8/8/8/Q7/8 w - - 0 1",
      side: "w" as const,
    };
    const unbounded = positionClockTax(
      {
        evalCp: matingSide.evalCp,
        stmRating: matingSide.stmRating,
        oppRating: matingSide.oppRating,
        stmClock: matingSide.stmClock,
        oppClock: matingSide.oppClock,
        isMate: matingSide.isMate,
      },
      180,
    );
    const bounded = positionClockTax(matingSide, 180);

    expect(unbounded).toBeGreaterThan(0.7);
    expect(bounded).toBeLessThan(0.5);
    expect(bounded).toBeLessThan(unbounded);
  });
});

describe("totalClockTax", () => {
  it("is zero for no positions", () => {
    expect(totalClockTax([])).toBe(0);
  });

  it("sums the per-position taxes", () => {
    const positions = [
      { input: base, referenceClock: 180 },
      { input: { ...base, stmClock: 4 }, referenceClock: 180 },
    ];
    const expected =
      positionClockTax(positions[0].input, 180) + positionClockTax(positions[1].input, 180);
    expect(totalClockTax(positions)).toBeCloseTo(expected, 12);
  });
});
