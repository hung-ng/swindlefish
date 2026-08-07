import { describe, expect, it } from "vitest";
import { MOVE_SOUND_PEAK_GAIN } from "./moveSound";

describe("move sound", () => {
  it("uses the approved audible peak gain", () => {
    expect(MOVE_SOUND_PEAK_GAIN).toBe(0.1);
  });
});
