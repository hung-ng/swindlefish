import { describe, expect, it } from "vitest";
import { formatGameResult, formatTimeControl, pickerOutcome } from "./gameMeta";

describe("formatTimeControl", () => {
  it("uses minutes for a whole-minute base", () => {
    expect(formatTimeControl("180+1")).toBe("3+1");
    expect(formatTimeControl("60+0")).toBe("1+0");
  });

  it("uses m:ss for a partial-minute base", () => {
    expect(formatTimeControl("90+30")).toBe("1:30+30");
    expect(formatTimeControl("30+0")).toBe("0:30+0");
  });

  it("formats a bare base with an explicit zero increment", () => {
    expect(formatTimeControl("180")).toBe("3+0");
    expect(formatTimeControl("600")).toBe("10+0");
  });

  it("preserves unsupported source values", () => {
    expect(formatTimeControl("-")).toBe("-");
    expect(formatTimeControl(null)).toBe("Unknown");
  });
});

describe("formatGameResult", () => {
  it("uses decimal draw notation", () => {
    expect(formatGameResult("1/2-1/2")).toBe("0.5-0.5");
    expect(formatGameResult("1-0")).toBe("1-0");
  });
});

describe("pickerOutcome", () => {
  it("states compact results from the account side", () => {
    expect(
      pickerOutcome({ ending: "checkmate", result: "1-0", playerIsWhite: true }),
    ).toEqual({
      label: "Won",
      kind: "win",
      method: "Checkmate",
    });
    expect(
      pickerOutcome({ ending: "timeout", result: "1-0", playerIsWhite: false }),
    ).toEqual({
      label: "Lost",
      kind: "loss",
      method: "Time",
    });
    expect(
      pickerOutcome({ ending: "draw", result: "1/2-1/2", playerIsWhite: false }),
    ).toEqual({
      label: "Draw",
      kind: "draw",
      method: null,
    });
  });

  it("names resignation compactly without rebuilding a sentence", () => {
    expect(
      pickerOutcome({ ending: "resignation", result: "0-1", playerIsWhite: false }),
    ).toEqual({ label: "Won", kind: "win", method: "Resignation" });
  });

  it.each([
    ["stalemate", "Stalemate"],
    ["insufficient-material", "Insufficient material"],
    ["repetition", "Repetition"],
    ["fifty-move", "50-move rule"],
    ["agreement", "Agreement"],
  ] as const)("names a %s draw", (ending, method) => {
    expect(
      pickerOutcome({ ending, result: "1/2-1/2", playerIsWhite: true }),
    ).toEqual({ label: "Draw", kind: "draw", method });
  });

  it("names a timeout draw when the opponent lacks mating material", () => {
    expect(
      pickerOutcome({ ending: "timeout", result: "1/2-1/2", playerIsWhite: true }),
    ).toEqual({ label: "Draw", kind: "draw", method: "Time / material" });
  });

  it("keeps unfinished exports honest", () => {
    expect(
      pickerOutcome({ ending: "unknown", result: "*", playerIsWhite: true }),
    ).toEqual({
      label: "Unfinished",
      kind: "unfinished",
      method: null,
    });
  });
});
