import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { clockTrace, formatLowClock } from "./clockTrace";

const WITH_CLOCKS = `[Event "Rated blitz game"]
[Site "https://lichess.org/ct123456"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:55] } 1... e5 { [%clk 0:02:50] } 2. Nf3 { [%clk 0:02:20] } 2... Nc6 { [%clk 0:00:04] } 1-0`;

const WITHOUT_CLOCKS = `[Event "Daily game"]
[Site "https://chess.com/game/1"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[TimeControl "1/86400"]

1. e4 e5 2. Nf3 Nc6 1-0`;

describe("clockTrace", () => {
  it("reads one player's own clock, in order", () => {
    const trace = clockTrace(parsePgn(WITH_CLOCKS), true);
    expect(trace?.readings).toEqual([175, 140]);
  });

  it("reads the other player's clock when the account had Black", () => {
    const trace = clockTrace(parsePgn(WITH_CLOCKS), false);
    expect(trace?.readings).toEqual([170, 4]);
  });

  it("reports the lowest point reached", () => {
    expect(clockTrace(parsePgn(WITH_CLOCKS), false)?.low).toBe(4);
    expect(clockTrace(parsePgn(WITH_CLOCKS), true)?.low).toBe(140);
  });

  it("carries the game's own starting clock as the scale", () => {
    // Without this a bullet game would be drawn as a cliff beside a classical
    // one; it is the same reference `gameClockTax` measures against.
    expect(clockTrace(parsePgn(WITH_CLOCKS), true)?.initialClock).toBe(180);
  });

  it("uses a berserked player's actual starting clock as the scale", () => {
    const game = parsePgn(`[Event "Berserk"]
[Site "https://lichess.org/clock-berserk"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteBerserk "true"]
[TimeControl "300+0"]

1. e4 { [%clk 0:02:25] } e5 { [%clk 0:04:55] } 1-0`);
    expect(clockTrace(game, true)?.initialClock).toBe(150);
    expect(clockTrace(game, false)?.initialClock).toBe(300);
  });

  it("is null when the export carried no clock tags at all", () => {
    // Daily and correspondence games. Null is what the picker renders as an
    // absence rather than inventing a zero (018 §4.2).
    expect(clockTrace(parsePgn(WITHOUT_CLOCKS), true)).toBeNull();
  });
});

describe("formatLowClock", () => {
  it("uses seconds under a minute and minutes above it", () => {
    expect(formatLowClock(4)).toBe("4s");
    expect(formatLowClock(59)).toBe("59s");
    expect(formatLowClock(72)).toBe("1:12");
    expect(formatLowClock(600)).toBe("10:00");
  });

  it("never renders a negative clock", () => {
    expect(formatLowClock(-3)).toBe("0s");
  });
});
