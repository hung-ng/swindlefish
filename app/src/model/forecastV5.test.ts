import { beforeAll, describe, expect, it, vi } from "vitest";
import { clockComparison } from "./clockTax";
import { parseInfoLine } from "../engine/uci";
import { parsePgn } from "../lichess/pgn";
import { assembleReview } from "../review/pipeline";
import { buildTimeline } from "../review/timeline";
import { forecastOutcome, geometry, loadModelV5, startingScore } from "./forecastV5";
import { practicalScore, withStmClock } from "./winprob";
import cases from "./goldensV5.json";

vi.mock("./curve", () => ({ ACTIVE_CURVE: "v5" }));
beforeAll(loadModelV5);

describe("v5 forecasts", () => {
  for (const [i, fixture] of cases.entries()) {
    it(`matches Python geometry, score, draw and flag risk for game ${i}`, () => {
      const game = parsePgn(fixture.pgn);
      const positions = assembleReview(game, true, []);
      for (const check of fixture.checks) {
        const row = positions.find((p) => p.ply === check.ply_index + 1)!;
        expect(row.input.site).toBe(fixture.site);
        const board = geometry(row.input.fen!);
        for (const [key, value] of Object.entries(board)) {
          expect(value, key).toBe((check as Record<string, number>)[key]);
        }
        expect(row.graded.scoreBefore).toBeCloseTo(check.score, 9);
        const forecast = row.beforeForecast!;
        expect(forecast.score).toBeCloseTo(check.live, 9);
        const { win, draw, loss, flag } = forecast.outcome!;
        expect(win + draw + loss).toBeCloseTo(1, 10);
        expect(win + draw / 2).toBeCloseTo(check.live, 9);
        expect(flag).toBeCloseTo(check.flag, 9);
        expect(draw).toBeCloseTo(check.draw, 9);
      }
    });
  }

  it("uses next-state clocks, history and perspective even on partial review", () => {
    const game = parsePgn(cases[0].pgn);
    for (const playerIsWhite of [true, false]) {
      const positions = assembleReview(game, playerIsWhite, []);
      const reviewed = {
        id: game.id,
        result: "win" as const,
        initialClock: game.initialClock,
        positions,
      };
      const full = buildTimeline({ game, playerIsWhite, reviewed });
      const partial = buildTimeline({
        game,
        playerIsWhite,
        reviewed: { ...reviewed, positions: positions.slice(0, 1) },
      });
      expect(partial[1].scoreAfter).toBeCloseTo(full[2].scoreBefore!, 10);
      expect(partial[1].outcome!.win + partial[1].outcome!.draw / 2).toBeCloseTo(
        full[2].scoreBefore!,
        10,
      );
      expect(partial[1].cost).toBe(positions[0].graded.cost);
      for (let j = 1; j < full.length - 1; j++) {
        expect(full[j].scoreAfter).toBeCloseTo(full[j + 1].scoreBefore!, 10);
      }
    }
  });

  it("cannot get worse with a better evaluation, more time or less opponent time", () => {
    for (const fixture of cases) {
      const rows = assembleReview(parsePgn(fixture.pgn), true, []);
      for (const { input } of rows.filter((_, i) => i % 10 === 0)) {
        const h = input.history!;
        const x = { ...input, isMate: false, mateMoves: undefined };
        const grid = [0, 1, 2, 5, 10, 20, 30, 60, 180, 600];
        const opponents = grid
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
          grid.map((t) => withStmClock(x, t)),
          opponents,
          [-1000, -500, -100, 0, 100, 500, 1000].map((evalCp) => ({ ...x, evalCp })),
        ]) {
          for (const live of [false, true]) {
            let last = 0;
            for (const v of seq) {
              const next = forecastOutcome(v, live)!.score;
              expect(next).toBeGreaterThanOrEqual(last - 1e-12);
              last = next;
            }
          }
        }
        expect(
          practicalScore({ ...x, isMate: true, evalCp: 10000, mateMoves: 3 }),
        ).toBeGreaterThanOrEqual(practicalScore({ ...x, evalCp: 1000 }));
      }
    }
  });

  it("compares live scores including flag risk and leaves the history intact", () => {
    const row = assembleReview(parsePgn(cases[0].pgn), true, [])[0];
    const input = withStmClock(row.input, 1);
    const result = clockComparison(input, 180);
    expect(result.actualScore).toBeCloseTo(forecastOutcome(input, true)!.score, 10);
    expect(result.referenceClock).toBe(11);
    expect(input.history!.stm_clock).toBe(1);
    expect(result.effect).toBeGreaterThanOrEqual(0);
    expect(clockComparison(withStmClock(row.input, 195), 180).referenceClock).toBe(185);
  });

  it("does not infer a next turn after a settled result or invent missing history", () => {
    const game = parsePgn(cases[0].pgn);
    const positions = assembleReview(game, true, []);
    const reviewed = {
      id: game.id,
      result: "win" as const,
      initialClock: game.initialClock,
      positions,
    };
    const terminal = buildTimeline({
      game: { ...game, ending: "checkmate", result: "1-0" },
      playerIsWhite: true,
      reviewed,
    });
    expect(terminal.at(-1)?.scoreAfter).toBe(1);
    expect(terminal.at(-1)?.outcome).toBeUndefined();
    const untagged = assembleReview({ ...game, clockTagged: false }, true, [])[0];
    expect(untagged.beforeForecast?.outcome).toBeUndefined();
    expect(untagged.beforeForecast?.score).toBeCloseTo(practicalScore(untagged.input, "v3.4"));
  });

  it("keeps mate distance and respects material bounds", () => {
    expect(parseInfoLine("info depth 12 score mate -4 pv g8h8")?.mateMoves).toBe(4);
    const row = assembleReview(parsePgn(cases[0].pgn), true, [])[0];
    const input = { ...row.input, fen: "7k/8/8/8/8/8/8/K7 b - - 0 1" };
    expect(forecastOutcome(input, true)?.outcome?.draw).toBeCloseTo(1);
    expect(practicalScore({ ...input, history: undefined })).toBe(0.5);
    expect(startingScore(2000, 1500, 180, 0)).toBeGreaterThan(0.75);
  });
});
