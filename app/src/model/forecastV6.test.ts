import { beforeAll, describe, expect, it, vi } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { parsePgn } from "../lichess/pgn";
import { assembleReview } from "../review/pipeline";
import { buildTimeline } from "../review/timeline";
import { forecastOutcome, startingScore } from "./forecastV5";
import { mistakeRisk } from "./mistake";
import { practicalScore, prepareCurve, withStmClock } from "./winprob";
import cases from "./goldensV5.json";
import checks from "./goldensV6.json";

vi.mock("./curve", () => ({ ACTIVE_CURVE: "v6" }));
beforeAll(prepareCurve);

function lines(moves: { uci: string; evalCp: number }[]): Candidate[] {
  return moves.map((m, i) => ({
    ...m,
    rank: i + 1,
    isMate: Math.abs(m.evalCp) === 10000,
    pv: [m.uci],
  }));
}

describe("v6 review", () => {
  for (const [i, fixture] of cases.entries()) {
    it(`reproduces the independent score, live outcomes and error risk for game ${i}`, () => {
      const game = parsePgn(fixture.pgn);
      const positions = assembleReview(game, true, []);
      for (const check of checks[i]) {
        const row = positions.find((p) => p.ply === check.ply + 1)!;
        expect(row.input.site).toBe(fixture.site);
        expect(row.graded.scoreBefore).toBeCloseTo(check.score, 9);
        expect(row.beforeForecast!.score).toBeCloseTo(check.live, 9);
        const { win, loss, draw, flag } = row.beforeForecast!.outcome!;
        expect(win + draw + loss).toBeCloseTo(1, 10);
        expect(win + draw / 2).toBeCloseTo(check.live, 9);
        expect(flag).toBeCloseTo(check.flag, 9);
        expect(draw).toBeCloseTo(check.draw, 9);
        expect(row.mistakeRisk).toBeUndefined();
        expect(mistakeRisk(row.input, lines(check.moves))).toBeCloseTo(check.risk, 9);
      }
    });
  }

  it("shows risk only when the reviewed player has ratings, clocks and a full search", () => {
    const game = parsePgn(cases[0].pgn);
    const { ply, risk, moves } = checks[0][0];
    const white = ply % 2 === 0;
    const search: Candidate[][] = [];
    search[ply] = lines(moves);
    const positions = assembleReview(game, white, search);
    const row = positions.find((p) => p.ply === ply + 1)!;
    expect(row.mistakeRisk).toBeCloseTo(risk, 9);
    const frames = buildTimeline({
      game,
      playerIsWhite: white,
      reviewed: { id: game.id, result: "win", initialClock: game.initialClock, positions },
    });
    expect(frames.find((frame) => frame.ply === ply + 1)!.mistakeRisk).toBeCloseTo(risk, 9);
    for (const other of [
      assembleReview(game, !white, search),
      assembleReview({ ...game, clockTagged: false }, white, search),
      assembleReview({ ...game, whiteRating: null }, white, search),
    ]) {
      expect(other.some((r) => r.mistakeRisk !== undefined)).toBe(false);
    }
    const choices = search[ply];
    for (const partial of [
      [],
      choices.slice(1),
      [{ ...choices[1], rank: 1 }, ...choices.slice(1)],
      [{ ...choices[0], evalCp: Number.NaN }, ...choices.slice(1)],
      [{ ...choices[0], rank: 2 }, ...choices.slice(1)],
      [{ ...choices[0], uci: "a1a1" }, ...choices.slice(1)],
    ]) {
      expect(mistakeRisk(row.input, partial)).toBeUndefined();
    }
    expect(mistakeRisk({ ...row.input, history: undefined }, choices)).toBeUndefined();
    expect(mistakeRisk({ ...row.input, fen: undefined }, choices)).toBeUndefined();
  });

  it("keeps the pre-move estimate fixed when the played move and its evaluation change", () => {
    const game = parsePgn(cases[1].pgn);
    const { ply, risk, moves } = checks[1][0];
    const search: Candidate[][] = [];
    search[ply] = lines(moves);
    const other = moves.find((m) => m.uci !== game.positions[ply].uci)!;
    const changed = game.positions.map((p, i) =>
      i === ply ? { ...p, uci: other.uci, lichessEvalCp: -800 } : p,
    );
    const review = assembleReview({ ...game, positions: changed }, ply % 2 === 0, search);
    expect(review.find((p) => p.ply === ply + 1)!.mistakeRisk).toBeCloseTo(risk, 9);
  });

  it("respects time, evaluation, material and fallback limits", () => {
    expect(startingScore(1800, 1300, 180, 0, "v6")).toBeGreaterThan(0.75);
    const grid = [0, 1, 2, 5, 10, 20, 60, 180, 600];
    for (const fixture of cases) {
      const rows = assembleReview(parsePgn(fixture.pgn), true, []);
      for (const { input } of rows.filter((_, i) => i % 12 === 0)) {
        const h = input.history!;
        const x = { ...input, isMate: false, mateMoves: undefined };
        const opp = grid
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
          opp,
          [-1000, -400, -50, 0, 50, 400, 1000].map((evalCp) => ({ ...x, evalCp })),
        ]) {
          for (const live of [false, true]) {
            let previous = 0;
            for (const v of seq) {
              const next = forecastOutcome(v, live, "v6")!.score;
              expect(next).toBeGreaterThanOrEqual(previous - 1e-12);
              previous = next;
            }
          }
        }
        const bare = { ...input, fen: "7k/8/8/8/8/8/8/K7 b - - 0 1" };
        expect(forecastOutcome(bare, true, "v6")?.outcome?.draw).toBeCloseTo(1);
        const missing = { ...input, history: undefined };
        expect(practicalScore(missing)).toBeCloseTo(practicalScore(missing, "v3.4"), 9);
      }
    }
  });
});
