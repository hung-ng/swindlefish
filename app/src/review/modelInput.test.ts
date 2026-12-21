import { describe, expect, it } from "vitest";
import {
  MODEL_FALLBACK_CLOCK,
  MODEL_FALLBACK_RATING,
  baseSecondsFrom,
  scratchModelInput,
  toModelInput,
} from "./modelInput";

describe("toModelInput", () => {
  it("passes known values through untouched", () => {
    const input = toModelInput({
      evalCp: 120,
      stmRating: 1820,
      oppRating: 1790,
      stmClock: 44,
      oppClock: 91,
      initialClock: 180,
    });
    expect(input).toEqual({
      evalCp: 120,
      stmRating: 1820,
      oppRating: 1790,
      stmClock: 44,
      oppClock: 91,
      isMate: false,
    });
  });

  it("carries a complete material-bound context through", () => {
    const input = toModelInput({
      evalCp: 900,
      stmRating: 1800,
      oppRating: 1750,
      stmClock: 12,
      oppClock: 45,
      initialClock: 180,
      fen: "7k/8/8/8/8/8/8/KQ6 w - - 0 1",
      side: "w",
    });

    expect(input.fen).toBe("7k/8/8/8/8/8/8/KQ6 w - - 0 1");
    expect(input.side).toBe("w");
  });

  it("flags a mate score, and only a mate score", () => {
    const base = {
      stmRating: 1500,
      oppRating: 1500,
      stmClock: 60,
      oppClock: 60,
      initialClock: 180,
    };
    expect(toModelInput({ ...base, evalCp: 10000 }).isMate).toBe(true);
    expect(toModelInput({ ...base, evalCp: -10000 }).isMate).toBe(true);
    // The clamp boundary is a centipawn score, not a mate, and must not be flagged.
    expect(toModelInput({ ...base, evalCp: 1000 }).isMate).toBe(false);
    expect(toModelInput({ ...base, evalCp: -9999 }).isMate).toBe(false);
  });

  it("supplies the model's own fallbacks for unknown values", () => {
    // Plan 018 §7.1: calculation still needs numbers, so the fallbacks survive —
    // but they live here, not in the parser, so the view can still tell that the
    // source said nothing.
    const input = toModelInput({
      evalCp: 0,
      stmRating: null,
      oppRating: null,
      stmClock: null,
      oppClock: null,
      initialClock: null,
    });
    expect(input.stmRating).toBe(MODEL_FALLBACK_RATING);
    expect(input.oppRating).toBe(MODEL_FALLBACK_RATING);
    expect(input.stmClock).toBe(MODEL_FALLBACK_CLOCK);
    expect(input.oppClock).toBe(MODEL_FALLBACK_CLOCK);
  });

  it("prefers the game's own starting clock over the flat fallback", () => {
    // This preserves `pipeline.ts`'s existing `?? game.initialClock` precedence.
    // A bullet game with a missing tag must not be scored as if it were 3+0.
    const input = toModelInput({
      evalCp: 0,
      stmRating: 1800,
      oppRating: 1800,
      stmClock: null,
      oppClock: null,
      initialClock: 60,
    });
    expect(input.stmClock).toBe(60);
    expect(input.oppClock).toBe(60);
  });

  it("falls back per field, not all or nothing", () => {
    const input = toModelInput({
      evalCp: 0,
      stmRating: 2100,
      oppRating: null,
      stmClock: 12,
      oppClock: null,
      initialClock: null,
    });
    expect(input.stmRating).toBe(2100);
    expect(input.oppRating).toBe(MODEL_FALLBACK_RATING);
    expect(input.stmClock).toBe(12);
    expect(input.oppClock).toBe(MODEL_FALLBACK_CLOCK);
  });
});

describe("scratchModelInput", () => {
  it("reverses rating and frozen-clock roles for Black to move", () => {
    const input = scratchModelInput({
      fen: "8/8/8/8/8/8/7k/K7 b - - 0 1",
      evalCp: 20,
      sideToMove: "b",
      whiteRating: 1400,
      blackRating: 1700,
      whiteClock: 12,
      blackClock: 45,
      initialClock: 180,
    });
    expect(input.stmRating).toBe(1700);
    expect(input.oppRating).toBe(1400);
    expect(input.stmClock).toBe(45);
    expect(input.oppClock).toBe(12);
  });
});

describe("time control for the v3.4 curve", () => {
  it("reads the base from the TimeControl header, including base 0", () => {
    expect(baseSecondsFrom("180+2")).toBe(180);
    expect(baseSecondsFrom("180")).toBe(180);
    expect(baseSecondsFrom("0+1")).toBe(0);
    expect(baseSecondsFrom("0")).toBeNull();
    expect(baseSecondsFrom("0+0")).toBeNull();
    expect(baseSecondsFrom("0+bad")).toBeNull();
    expect(baseSecondsFrom("+1")).toBeNull();
    expect(baseSecondsFrom("-")).toBeNull();
    expect(baseSecondsFrom("1/259200")).toBeNull();
    expect(baseSecondsFrom(null)).toBeNull();
  });

  it("carries base and increment when the source gives a time control", () => {
    const input = toModelInput({
      evalCp: 120,
      stmRating: 1820,
      oppRating: 1790,
      stmClock: 44,
      oppClock: 91,
      initialClock: 180,
      timeControl: "180+2",
      increment: 2,
    });
    expect(input.baseSeconds).toBe(180);
    expect(input.increment).toBe(2);
  });

  it("keeps base 0 for a 0+1 game", () => {
    const input = toModelInput({
      evalCp: 0,
      stmRating: 1500,
      oppRating: 1500,
      stmClock: 3,
      oppClock: 4,
      initialClock: 1,
      timeControl: "0+1",
      increment: 1,
    });
    expect(input.baseSeconds).toBe(0);
    expect(input.increment).toBe(1);
  });

  it("falls back to the starting clock and no increment when the header is unknown", () => {
    const input = toModelInput({
      evalCp: 0,
      stmRating: 1500,
      oppRating: 1500,
      stmClock: 30,
      oppClock: 30,
      initialClock: 300,
      timeControl: null,
      increment: null,
    });
    expect(input.baseSeconds).toBe(300);
    expect(input.increment).toBe(0);
  });

  it("forwards the time control through scratchModelInput", () => {
    const input = scratchModelInput({
      fen: "8/8/8/8/8/8/7k/K7 w - - 0 1",
      evalCp: 20,
      sideToMove: "w",
      whiteRating: 1400,
      blackRating: 1700,
      whiteClock: 12,
      blackClock: 45,
      initialClock: 60,
      timeControl: "60+1",
      increment: 1,
    });
    expect(input.baseSeconds).toBe(60);
    expect(input.increment).toBe(1);
  });
});
