import { describe, expect, it } from "vitest";
import { canMate, scoreBounds } from "./matingMaterial";

describe("canMate", () => {
  it("recognises major pieces and pawns as mating material", () => {
    expect(canMate("7k/8/8/8/8/8/8/KQ6 w - - 0 1", "w")).toBe(true);
    expect(canMate("7k/8/8/8/8/8/8/KR6 w - - 0 1", "w")).toBe(true);
    expect(canMate("7k/8/8/8/8/8/8/KP6 w - - 0 1", "w")).toBe(true);
  });

  it("recognises a bishop and knight or two knights as mating material", () => {
    expect(canMate("7k/8/8/8/8/8/8/KBN5 w - - 0 1", "w")).toBe(true);
    expect(canMate("7k/8/8/8/8/8/8/KNN5 w - - 0 1", "w")).toBe(true);
  });

  it("treats a lone knight as unable to mate a bare king or king and queen", () => {
    expect(canMate("7k/8/8/8/8/8/8/KN6 w - - 0 1", "w")).toBe(false);
    expect(canMate("7k/8/8/8/8/8/6q1/KN6 w - - 0 1", "w")).toBe(false);
  });

  it.each(["p", "r", "n", "b"])(
    "allows an enemy %s to complete a lone knight's mating net",
    (piece) => {
      expect(canMate(`7k/8/8/8/8/8/6${piece}1/KN6 w - - 0 1`, "w")).toBe(true);
    },
  );

  it("requires bishops to reach both square colours when no pawn or knight remains", () => {
    const oneComplex = "7k/8/8/b7/8/8/8/K1B5 w - - 0 1";
    const bothComplexes = "7k/8/8/1b6/8/8/8/K1B5 w - - 0 1";

    expect(canMate(oneComplex, "w")).toBe(false);
    expect(canMate(bothComplexes, "w")).toBe(true);
  });

  it("fails open for malformed FEN instead of imposing a false bound", () => {
    expect(canMate("not-a-fen", "w")).toBe(true);
  });
});

describe("scoreBounds", () => {
  it("leaves an ordinary position unbounded when both sides can mate", () => {
    expect(scoreBounds("6qk/8/8/8/8/8/8/KQ6 w - - 0 1", "w")).toEqual({ lo: 0, hi: 1 });
  });

  it("floors the mating side at a draw when the opponent cannot mate", () => {
    expect(scoreBounds("7k/8/8/8/8/8/8/KQ6 w - - 0 1", "w")).toEqual({
      lo: 0.5,
      hi: 1,
    });
  });

  it("caps the non-mating side at a draw", () => {
    expect(scoreBounds("7k/8/8/8/8/8/8/KQ6 w - - 0 1", "b")).toEqual({
      lo: 0,
      hi: 0.5,
    });
  });

  it("fixes a dead position at a draw", () => {
    expect(scoreBounds("7k/8/8/8/8/8/8/K7 w - - 0 1", "w")).toEqual({
      lo: 0.5,
      hi: 0.5,
    });
  });
});
