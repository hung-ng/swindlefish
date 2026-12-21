import { beforeAll, describe, expect, it, vi } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { assembleReview } from "../review/pipeline";
import { forecastOutcome, startingScore } from "./forecastV5";
import { practicalScore, prepareCurve, withStmClock } from "./winprob";
import cases from "./goldensV5.json";
import risk from "./goldensV6.json";
import checks from "./goldensV61.json";

vi.mock("./curve", () => ({ ACTIVE_CURVE: "v6.1" }));
beforeAll(prepareCurve);

describe("v6.1 review", () => {
  for (const [i, fixture] of cases.entries()) {
    it(`matches Python for the played and live forecasts in game ${i}`, () => {
      const game = parsePgn(fixture.pgn);
      const positions = assembleReview(game, true, []);
      for (const check of checks[i]) {
        const row = positions.find((p) => p.ply === check.ply + 1)!;
        const { win, draw, loss, flag } = row.beforeForecast!.outcome!;
        expect(row.graded.scoreBefore).toBeCloseTo(check.score, 9);
        expect(row.beforeForecast!.score).toBeCloseTo(check.live, 9);
        expect(win + loss + draw).toBeCloseTo(1, 10);
        expect(win + draw / 2).toBeCloseTo(check.live, 9);
        expect(draw).toBeCloseTo(check.draw, 9);
        expect(flag).toBeCloseTo(check.flag, 9);
      }
    });
  }

  it("retains v6 risk in a classical review", () => {
    const { ply, moves, risk: expected } = risk[0][0];
    const search = [];
    search[ply] = moves.map((move, i) => ({
      ...move,
      rank: i + 1,
      isMate: Math.abs(move.evalCp) === 10000,
      pv: [move.uci],
    }));
    const rows = assembleReview(parsePgn(cases[0].pgn), ply % 2 === 0, search);
    expect(rows.find((row) => row.ply === ply + 1)!.mistakeRisk).toBeCloseTo(expected, 9);
  });

  it("preserves material bounds, fallback and monotonicity across the clock cutoffs", () => {
    expect(startingScore(1800, 1300, 180, 0, "v6.1")).toBeGreaterThan(0.75);
    const times = [0, 1, 5, 10, 14, 15, 16, 60, 600];
    for (const fixture of cases) {
      const rows = assembleReview(parsePgn(fixture.pgn), true, []);
      for (const { input } of rows.filter((_, i) => i % 12 === 0)) {
        const h = input.history!;
        const x = { ...input, isMate: false, mateMoves: undefined };
        const opp = times
          .map((t) => ({
            ...x,
            oppClock: t,
            history: {
              ...h,
              opp_clock: t,
              clock_share: h.stm_clock + t > 0 ? h.stm_clock / (h.stm_clock + t) : 0.5,
            },
          }))
          .reverse();
        for (const seq of [
          times.map((t) => withStmClock(x, t)),
          opp,
          [-1000, -400, -20, 0, 20, 400, 1000].map((evalCp) => ({ ...x, evalCp })),
        ]) {
          for (const live of [true, false]) {
            let previous = 0;
            for (const v of seq) {
              const next = forecastOutcome(v, live, "v6.1")!.score;
              expect(next).toBeGreaterThanOrEqual(previous - 1e-12);
              previous = next;
            }
          }
        }
        const bare = { ...input, fen: "7k/8/8/8/8/8/8/K7 b - - 0 1" };
        expect(forecastOutcome(bare, true, "v6.1")!.outcome!.draw).toBeCloseTo(1);
        const missing = { ...input, history: undefined };
        expect(practicalScore(missing)).toBeCloseTo(practicalScore(missing, "v3.4"), 9);
      }
    }
  });
});
