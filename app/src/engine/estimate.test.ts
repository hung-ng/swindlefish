import { describe, expect, it } from "vitest";
import { SECONDS_PER_POSITION_PER_ENGINE, estimateSeconds, formatEstimate } from "./estimate";

describe("estimateSeconds", () => {
  it("divides the work across the pool", () => {
    // Positions are independent, so eight engines finish a fixed list in
    // roughly an eighth of the time one engine would take.
    const one = estimateSeconds(80, { engines: 1, threadsEach: 1 });
    const eight = estimateSeconds(80, { engines: 8, threadsEach: 1 });
    expect(eight).toBeLessThan(one);
    expect(eight).toBeCloseTo(one / 8, 5);
  });

  it("credits threaded engines with being faster per position", () => {
    // Measured in stockfish.ts: 4 engines x 2 threads beat 8 x 1 thread on the
    // same 23 positions, so threads must not be ignored.
    const single = estimateSeconds(80, { engines: 4, threadsEach: 1 });
    const threaded = estimateSeconds(80, { engines: 4, threadsEach: 2 });
    expect(threaded).toBeLessThan(single);
  });

  it("never returns zero for a real game", () => {
    expect(estimateSeconds(80, { engines: 64, threadsEach: 4 })).toBeGreaterThan(0);
  });

  it("scales with the number of positions", () => {
    const plan = { engines: 4, threadsEach: 2 };
    expect(estimateSeconds(160, plan)).toBeCloseTo(estimateSeconds(80, plan) * 2, 5);
  });

  it("uses a per-engine rate anchored to the measured cost", () => {
    expect(estimateSeconds(1, { engines: 1, threadsEach: 1 })).toBeCloseTo(
      SECONDS_PER_POSITION_PER_ENGINE,
      5,
    );
  });

  it("lands within 2x of the real measured review", () => {
    // Ground truth from plan 019's browser verification: 68 plies on an 8-core
    // machine (4 engines x 2 threads) completed in 7.83s. An estimate is
    // allowed to be conservative, but the old one was ~35x over — that is what
    // made it useless. Pinned so the constant cannot silently drift back.
    const estimate = estimateSeconds(68, { engines: 4, threadsEach: 2 });
    const actual = 7.83;
    expect(estimate).toBeGreaterThan(actual * 0.5);
    expect(estimate).toBeLessThan(actual * 2);
  });
});

describe("formatEstimate", () => {
  it("reports seconds below a minute rather than rounding up to '1 min'", () => {
    // The old estimator floored at 1 min, which overstated a sub-second review
    // by roughly sixty times.
    expect(formatEstimate(8)).toBe("≈8 sec");
  });

  it("reports whole minutes above a minute", () => {
    expect(formatEstimate(150)).toBe("≈3 min");
  });

  it("never reports zero", () => {
    expect(formatEstimate(0.2)).toBe("≈1 sec");
  });
});
