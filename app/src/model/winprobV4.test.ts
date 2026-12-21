import { beforeAll, describe, expect, it, vi } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { assembleReview, stateEval } from "../review/pipeline";
import { baseSecondsFrom } from "../review/modelInput";
import goldens from "./goldensV4.json";
import modelV4 from "./modelV4.json";
import { historyFeatures } from "./featuresV4";
import { treesLogit, type TreeModel } from "./trees";
import { featuresV4, loadModelV4, practicalScore, withStmClock } from "./winprob";

vi.mock("./curve", () => ({ ACTIVE_CURVE: "v4" }));

beforeAll(async () => {
  await loadModelV4();
});

interface GoldenCase {
  pgn: string;
  plies: number[];
  features: Record<string, (number | null)[]>;
  eval_scalar: number[];
  is_mate: number[];
  logit: number[];
}

const cases = goldens.cases as GoldenCase[];

function close(actual: number, expected: number | null, tol: number): boolean {
  if (expected === null) return Number.isNaN(actual);
  return Math.abs(actual - expected) <= tol * Math.max(1, Math.abs(expected));
}

function inputsFor(c: GoldenCase) {
  const game = parsePgn(c.pgn);
  const history = {
    positions: game.positions,
    evalAt: (s: number) => stateEval(game, s),
    baseSeconds: baseSecondsFrom(game.timeControl) ?? 180,
    increment: game.increment ?? 0,
    whiteRating: game.whiteRating ?? 1500,
    blackRating: game.blackRating ?? 1500,
  };
  return { game, history };
}

describe("v4 model artifact", () => {
  it("rebuilds the next position even before the following move is graded", () => {
    const game = parsePgn(cases[0].pgn);
    const full = assembleReview(game, true, []);
    const row = full.find((p, i) => full[i + 1]?.ply === p.ply + 1)!;
    const early = assembleReview({
      ...game,
      positions: game.positions.map((p) =>
        p.ply <= row.ply ? p : { ...p, lichessEvalCp: null },
      ),
    }, true, []);
    const last = early.at(-1)!;
    expect(last.ply).toBe(row.ply);
    const next = full.find((p) => p.ply === row.ply + 1)!;
    expect(last.afterForecast!.score).toBeCloseTo(practicalScore(next.input, "v4"), 10);
    expect(last.graded.cost).toBe(row.graded.cost);
  });

  it("has the features the goldens were generated with", () => {
    expect(modelV4.features).toEqual(goldens.model_features);
    const { history } = inputsFor(cases[0]);
    const h = historyFeatures(history, cases[0].plies[0]);
    const known = new Set([...Object.keys(h), "ev_cp", "mate_sign", "mate_moves", "v34_logit"]);
    expect(modelV4.features.filter((name) => !known.has(name))).toEqual([]);
    expect(cases.length).toBeGreaterThanOrEqual(20);
  });
});

describe("v4 history features match Python on rebuilt games", () => {
  for (const [k, c] of cases.entries()) {
    it(`game ${k} (${c.plies.length} plies)`, () => {
      const { game, history } = inputsFor(c);
      c.plies.forEach((ply, row) => {
        // The app's own eval of this state must equal the row's.
        // `+ 0` folds the -0 a negated zero eval produces.
        expect((stateEval(game, ply) ?? Number.NaN) + 0).toBe(c.eval_scalar[row]);
        const h = historyFeatures(history, ply);
        for (const [name, values] of Object.entries(c.features)) {
          if (name in h) {
            if (!close(h[name], values[row], 1e-9)) {
              throw new Error(`ply ${ply} ${name}: ${h[name]} vs ${values[row]}`);
            }
          }
        }
        const x = featuresV4({
          evalCp: c.eval_scalar[row],
          isMate: c.is_mate[row] === 1,
          stmRating: h.stm_rating,
          oppRating: h.opp_rating,
          stmClock: h.stm_clock,
          oppClock: h.opp_clock,
          history: h,
        });
        expect(x).not.toBeNull();
        const v34 = x![modelV4.features.indexOf("v34_logit")];
        expect(close(v34, c.features.v34_logit[row], 1e-9)).toBe(true);
        const p = practicalScore(
          {
            evalCp: c.eval_scalar[row],
            isMate: c.is_mate[row] === 1,
            stmRating: h.stm_rating,
            oppRating: h.opp_rating,
            stmClock: h.stm_clock,
            oppClock: h.opp_clock,
            history: h,
          },
          "v4",
        );
        const expected = 1 / (1 + Math.exp(-c.logit[row]));
        expect(Math.abs(p - expected)).toBeLessThan(1e-9);
      });
    });
  }
});

describe("v4 never falls as the eval rises", () => {
  it("holds on every golden position's history over the full eval range", () => {
    for (const c of cases.slice(0, 6)) {
      const { history } = inputsFor(c);
      for (const ply of c.plies.filter((_, i) => i % 7 === 0)) {
        const h = historyFeatures(history, ply);
        let previous = -Infinity;
        for (let evalCp = -1200; evalCp <= 1200; evalCp += 25) {
          const p = practicalScore(
            {
              evalCp,
              stmRating: h.stm_rating,
              oppRating: h.opp_rating,
              stmClock: h.stm_clock,
              oppClock: h.opp_clock,
              history: h,
            },
            "v4",
          );
          expect(p).toBeGreaterThanOrEqual(previous);
          previous = p;
        }
      }
    }
  });
});

describe("v4 keeps mates ordered against the eval", () => {
  it("never scores a mate below the clamped non-mate eval, or being mated above it", () => {
    let raised = 0;
    for (const c of cases) {
      const { history } = inputsFor(c);
      for (const ply of c.plies) {
        const h = historyFeatures(history, ply);
        const base = {
          stmRating: h.stm_rating,
          oppRating: h.opp_rating,
          stmClock: h.stm_clock,
          oppClock: h.opp_clock,
          history: h,
        };
        const mating = practicalScore({ ...base, evalCp: 10000, isMate: true }, "v4");
        const mated = practicalScore({ ...base, evalCp: -10000, isMate: true }, "v4");
        const best = practicalScore({ ...base, evalCp: 1500 }, "v4");
        const worst = practicalScore({ ...base, evalCp: -1500 }, "v4");
        expect(mating).toBeGreaterThanOrEqual(best);
        expect(mated).toBeLessThanOrEqual(worst);
        const x = featuresV4({ ...base, evalCp: 10000, isMate: true })!;
        if (treesLogit(modelV4 as TreeModel, x) < Math.log(mating / (1 - mating))) raised += 1;
      }
    }
    // The guard is doing work on these games, not passing by.
    expect(raised).toBeGreaterThan(0);
  });
});

describe("v4 falls back to v3.4 without history", () => {
  it("scores a bare input exactly like v3.4", () => {
    const input = { evalCp: 250, stmRating: 1700, oppRating: 1650, stmClock: 40, oppClock: 55 };
    expect(practicalScore(input, "v4")).toBe(practicalScore(input, "v3.4"));
  });
});

describe("v4 clock counterfactuals", () => {
  it("uses Black's actual starting clock for the first decision and time spent", () => {
    const game = parsePgn(`[Event "Berserk"]
[Result "*"]
[TimeControl "180+0"]
[BlackBerserk "true"]

1. e4 { [%clk 0:03:00] } e5 { [%clk 0:01:26] } 2. Nf3 { [%clk 0:02:50] } *`);
    const history = {
      positions: game.positions, whiteRating: 1500, blackRating: 1500,
      baseSeconds: 180, increment: 0, evalAt: () => 0,
    };
    expect(historyFeatures(history, 1).stm_clock).toBe(90);
    expect(historyFeatures(history, 2).opp_last_spent).toBe(4);
    expect(historyFeatures(history, 3).stm_mean_spent).toBe(4);
  });

  it("moves the history's clock with the input's, so the clock tax is not zero", () => {
    const c = cases[0];
    const { history } = inputsFor(c);
    const ply = c.plies[Math.floor(c.plies.length / 2)];
    const h = historyFeatures(history, ply);
    const input = {
      evalCp: 150,
      stmRating: h.stm_rating,
      oppRating: h.opp_rating,
      stmClock: h.stm_clock,
      oppClock: h.opp_clock,
      history: h,
    };
    const fresh = withStmClock(input, h.stm_clock + 120);
    expect(fresh.stmClock).toBe(h.stm_clock + 120);
    expect(fresh.history!.stm_clock).toBe(h.stm_clock + 120);
    expect(fresh.history!.clock_share).toBeCloseTo(
      (h.stm_clock + 120) / (h.stm_clock + 120 + h.opp_clock),
      12,
    );
    expect(h.stm_clock).toBe(input.history.stm_clock);
    expect(practicalScore(fresh, "v4")).not.toBe(practicalScore(input, "v4"));
  });

  it("leaves an input without history as a plain clock swap", () => {
    const input = { evalCp: 0, stmRating: 1500, oppRating: 1500, stmClock: 30, oppClock: 30 };
    expect(withStmClock(input, 90)).toEqual({ ...input, stmClock: 90 });
  });
});
