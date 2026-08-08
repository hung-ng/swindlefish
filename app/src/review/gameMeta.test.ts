import { describe, expect, it } from "vitest";
import {
  formatGameResult,
  formatPlayedAt,
  formatTimeControl,
  pickerOutcome,
} from "./gameMeta";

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

describe("formatPlayedAt", () => {
  // A fixed reference, so none of these can flake with the wall clock.
  const NOW = Date.parse("2026-08-08T12:00:00Z");
  const ago = (ms: number) => NOW - ms;

  const MINUTE = 60_000;
  const HOUR = 60 * MINUTE;
  const DAY = 24 * HOUR;

  it("says nothing when the export carried no date", () => {
    expect(formatPlayedAt(null, NOW)).toBeNull();
  });

  it("uses minutes and hours within the day", () => {
    expect(formatPlayedAt(ago(5 * MINUTE), NOW)).toMatch(/5 minutes ago/);
    expect(formatPlayedAt(ago(2 * HOUR), NOW)).toMatch(/2 hours ago/);
  });

  it("rounds a just-played game up to a minute rather than saying 0", () => {
    expect(formatPlayedAt(ago(3_000), NOW)).toMatch(/1 minute ago/);
  });

  it("says yesterday rather than 1 day ago", () => {
    // What `numeric: "auto"` buys: the phrase a reader would actually use.
    expect(formatPlayedAt(ago(DAY + HOUR), NOW)).toMatch(/yesterday/i);
  });

  it("switches to an absolute date past a week", () => {
    const formatted = formatPlayedAt(ago(30 * DAY), NOW);
    // "37 days ago" is less useful than a date the reader can place.
    expect(formatted).not.toMatch(/ago/);
    expect(formatted).toMatch(/Jul/);
  });

  it("includes the year only when it differs from the current one", () => {
    expect(formatPlayedAt(Date.parse("2026-02-03T09:00:00Z"), NOW)).not.toMatch(/2026/);
    expect(formatPlayedAt(Date.parse("2025-02-03T09:00:00Z"), NOW)).toMatch(/2025/);
  });

  it("declines to assert a date in the future", () => {
    // A source clock running ahead must not produce "in 3 minutes".
    expect(formatPlayedAt(NOW + 5 * DAY, NOW)).toBeNull();
  });

  it("tolerates minor clock skew as just-now rather than dropping it", () => {
    expect(formatPlayedAt(NOW + 30_000, NOW)).toMatch(/minute/);
  });
});

describe("formatTimeControl, correspondence", () => {
  it("reads chess.com's daily notation as days per move", () => {
    // "1/86400" reached the picker verbatim before this: it matched neither the
    // bare-seconds nor the base+increment form.
    expect(formatTimeControl("1/86400")).toBe("1 day/move");
    expect(formatTimeControl("1/172800")).toBe("2 days/move");
    expect(formatTimeControl("1/43200")).toBe("0.5 days/move");
  });

  it("names the format when the period is unusable", () => {
    expect(formatTimeControl("1/0")).toBe("Correspondence");
  });
});
