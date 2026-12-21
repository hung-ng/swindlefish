import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { assembleReview } from "../review/pipeline";
import { clockRiskV62 } from "./clockV62";
import { forecastOutcome, loadModelV5, loadModelV6, v5Inputs } from "./forecastV5";
import cases from "./goldensClockV62.json";
import clock from "./modelClockV62.json";
import { prepareCurve, withStmClock } from "./winprob";

vi.hoisted(() => {
  vi.stubEnv("VITE_SWINDLEFISH_CLOCK", "last3");
});
vi.mock("./curve", () => ({ ACTIVE_CURVE: "v6.1" }));

beforeAll(prepareCurve);
afterAll(() => {
  vi.unstubAllEnvs();
});

describe("the Lichess clock inside three seconds", () => {
  it("supplies every feature used by the short clock model", () => {
    const position = assembleReview(parsePgn(cases[0].pgn), true, []).find((p) => p.input.history)!;
    const values = v5Inputs(position.input)!;
    expect(clock.tree.features.filter((key) => !Object.hasOwn(values, key))).toEqual([]);
  });

  for (const fixture of cases) {
    const game = parsePgn(fixture.pgn);
    it(`matches Python through the final, unplayed turn at ${game.timeControl}`, () => {
      const rows = assembleReview(game, true, []);
      expect(rows).toHaveLength(fixture.checks.length - 1);
      for (const check of fixture.checks) {
        const row = rows.find((r) => r.ply === check.ply + 1);
        const live = row ? row.beforeForecast! : rows.at(-1)!.afterForecast!;
        expect(live.outcome!.flag).toBeCloseTo(check.flag, 10);
        expect(live.score).toBeCloseTo(check.live, 10);
        if (row) expect(row.graded.scoreBefore).toBeCloseTo(check.score, 10);
      }
    });
  }

  it("keeps both risk and live score monotone across the three-second boundary", () => {
    const rows = assembleReview(parsePgn(cases[0].pgn), true, []);
    const times = [0, 0.5, 0.6, 1, 1.5, 2, 2.999, 3, 4, 10];
    for (const { input } of rows) {
      const own = times.map((t) => withStmClock(input, t));
      const h = input.history!;
      const other = times
        .map((t) => ({
          ...input,
          oppClock: t,
          history: {
            ...h,
            opp_clock: t,
            clock_share: h.stm_clock + t > 0 ? h.stm_clock / (h.stm_clock + t) : 0.5,
          },
        }))
        .reverse();
      for (const seq of [own, other]) {
        let risk = 1;
        let score = 0;
        for (const x of seq) {
          const forecast = forecastOutcome(x, true, "v6.1")!;
          expect(forecast.outcome!.flag).toBeLessThanOrEqual(risk + 1e-12);
          expect(forecast.score).toBeGreaterThanOrEqual(score - 1e-12);
          risk = forecast.outcome!.flag;
          score = forecast.score;
        }
      }
    }
  });

  it("preserves the baseline outside the window and applies its floor inside", () => {
    const { input } = assembleReview(parsePgn(cases[0].pgn), true, []).at(-1)!;
    const original = v5Inputs(input)!;
    for (const stm_clock of [-1, NaN, 3, 3.5, Infinity]) {
      const x = { ...original, stm_clock };
      expect(clockRiskV62(x, (f) => (f === x ? 0.2 : 0.1))).toBe(0.2);
    }
    expect(clockRiskV62({ ...original, opp_clock: NaN }, () => 0.2)).toBe(0.2);
    const baseline = vi.fn(() => 1);
    expect(clockRiskV62({ ...original, stm_clock: 1 }, baseline)).toBe(1);
    expect(baseline).toHaveBeenCalledExactlyOnceWith({ ...original, stm_clock: 3 });
  });

  it("leaves other sites, older curves, disabled builds and played grades alone", async () => {
    const rows = assembleReview(parsePgn(cases[0].pgn), true, []);
    await Promise.all([loadModelV5(), loadModelV6()]);
    vi.resetModules();
    vi.stubEnv("VITE_SWINDLEFISH_CLOCK", "");
    const unloaded = await import("./clockV62");
    expect(unloaded.clockRiskV62({ stm_clock: 0, opp_clock: 1 }, () => 0.123)).toBe(0.123);
    const frozen = await import("./forecastV5");
    await Promise.all([frozen.loadModelV5(), frozen.loadModelV6(), frozen.loadModelV61()]);
    for (const { input, ply } of rows) {
      const expected = cases[0].checks[ply - 2].before;
      expect(frozen.forecastOutcome(input, true, "v6.1")!.outcome!.flag).toBeCloseTo(expected, 10);
      for (const site of ["chesscom", undefined] as const) {
        const other = { ...input, site };
        expect(forecastOutcome(other, true, "v6.1")).toEqual(
          frozen.forecastOutcome(other, true, "v6.1"),
        );
      }
      for (const version of ["v5", "v6"] as const) {
        expect(forecastOutcome(input, true, version)).toEqual(
          frozen.forecastOutcome(input, true, version),
        );
      }
      expect(forecastOutcome(input, false, "v6.1")).toEqual(
        frozen.forecastOutcome(input, false, "v6.1"),
      );
    }
  });
});
