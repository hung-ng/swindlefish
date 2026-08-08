import { describe, expect, it } from "vitest";
import { MOVE_SOUND_MIN_INTERVAL_MS, MOVE_SOUND_PEAK_GAIN, soundKindFor } from "./moveSound";

describe("move sound", () => {
  it("uses the approved audible peak gain", () => {
    expect(MOVE_SOUND_PEAK_GAIN).toBe(0.1);
  });

  it("rate-limits below the OS key-repeat interval", () => {
    // A held arrow key repeats at roughly 30/sec, which without this turns the
    // sound into a machine gun. Autoplay's own 1000ms cadence is unaffected.
    expect(MOVE_SOUND_MIN_INTERVAL_MS).toBeGreaterThan(1000 / 30);
    expect(MOVE_SOUND_MIN_INTERVAL_MS).toBeLessThan(200);
  });

  describe("soundKindFor", () => {
    it("reads the ordinary cases straight off SAN", () => {
      expect(soundKindFor("e4")).toBe("move");
      expect(soundKindFor("exd5")).toBe("capture");
      expect(soundKindFor("O-O")).toBe("castle");
      expect(soundKindFor("O-O-O")).toBe("castle");
      expect(soundKindFor("Qh5+")).toBe("check");
    });

    it("prefers check over capture when a move is both", () => {
      // Layering the two made a checking capture read as neither; check is the
      // more urgent fact, so it wins outright.
      expect(soundKindFor("Qxf7+")).toBe("check");
      expect(soundKindFor("Qxf7#")).toBe("check");
    });

    it("marks the final ply as the end regardless of what the move did", () => {
      expect(soundKindFor("Qxf7#", true)).toBe("end");
      expect(soundKindFor("e4", true)).toBe("end");
    });
  });
});
