import { describe, expect, it, vi } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { humanFeatures } from "./humanFeatures";
import examples from "./humanGoldens.json";
import { counts } from "./humanWeights.json";
import type { TreeModel } from "./trees";
import type { PracticalInput } from "./winprob";

function inputs({ fen, history, moves }: (typeof examples)[number]) {
  const input: PracticalInput = {
    fen,
    history,
    stmRating: history.stm_rating,
    oppRating: history.opp_rating,
    stmClock: history.stm_clock,
    oppClock: history.opp_clock,
    evalCp: moves[0].evalCp,
  };
  const candidates: Candidate[] = moves.map((m, i) => ({
    ...m,
    rank: i + 1,
    isMate: Math.abs(m.evalCp) === 10000,
    pv: [m.uci],
  }));
  return { input, candidates };
}

describe("pre-move human policy", () => {
  for (const example of examples) {
    it(`matches all 88 Python features for ${example.moves[0].uci} in ${example.fen}`, () => {
      const { candidates } = inputs(example);
      const x = humanFeatures(example.fen, example.history, candidates, counts);
      expect(x?.rows[0]).toEqual(example.firstFeatures);
    });
  }

  it.each(["classical", "nnue"] as const)("matches Python rankings and %s risk", async (mode) => {
    vi.resetModules();
    vi.doMock("../engine/evaluator", () => ({ USE_NNUE: mode === "nnue" }));
    const { loadHumanModel, humanPrediction } = await import("./human");
    const { input, candidates } = inputs(examples[0]);
    expect(humanPrediction(input, candidates)).toBeUndefined();
    await Promise.all([loadHumanModel(), loadHumanModel()]);
    for (const row of examples) {
      const { input, candidates } = inputs(row);
      const result = humanPrediction(input, candidates)!;
      const expected = row.moves.map(({ uci }, i) => ({ uci, san: row.san[i], p: row.probabilities[i] }));
      expected.sort((a, b) => b.p - a.p);
      expect(result.moves.map((m) => m.uci)).toEqual(expected.map((m) => m.uci));
      expect(result.moves.reduce((sum, m) => sum + m.probability, 0)).toBeCloseTo(1, 12);
      for (const [i, m] of result.moves.entries()) {
        expect(m.san).toEqual(expected[i].san);
        expect(Math.abs(m.probability - expected[i].p)).toBeLessThan(0.000002);
      }
      expect(result.risk).toBeCloseTo(row.risk[mode], 11);
    }
    vi.doUnmock("../engine/evaluator");
  });

  it("shares context and risk with an external policy without extracting move features", async () => {
    const { riskFromWeights } = await import("./predictionContext");
    const { default: risk } = await import("./humanRisk.json");
    const row = examples[0];
    const { candidates } = inputs(row);
    const full = humanFeatures(row.fen, row.history, candidates, counts)!;
    const x = humanFeatures(row.fen, row.history, candidates)!;
    expect(x).toEqual({ ...full, rows: [] });
    expect(humanFeatures(row.fen, row.history, candidates.slice(1))).toBeUndefined();
    const score = (p: number[]) =>
      riskFromWeights(x.context, x.losses, p, risk.tree as TreeModel, risk.scale);
    expect(score(row.probabilities.map((p) => p * 0.75))).toBeCloseTo(row.risk.classical, 11);
    for (const p of [[], [1], x.losses.map(() => 0), [-1, ...row.probabilities.slice(1)]]) {
      expect(() => score(p)).toThrow(RangeError);
    }
    const entropySplit: TreeModel = {
      format: "swindlefish-trees-2", features: ["entropy"], baseline: 0, thresholds: [[0]],
      trees: [{ f: [0, -1, -1], t: [0, 0, 1], m: [0, 0, 0], r: [2, 0, 0] }],
    };
    expect(riskFromWeights({}, [0, 0.2], [0.7, 0], entropySplit, [1, 0])).toBe(0.5);
  });

  it("rejects partial, illegal, duplicated and out-of-order searches or missing context", async () => {
    const { loadHumanModel, humanPrediction } = await import("./human");
    await loadHumanModel();
    const { input, candidates } = inputs(examples[0]);
    for (const changes of [
      { fen: undefined }, { fen: "not a FEN" }, { history: undefined },
      { history: { ...input.history, stm_clock: Number.NaN } },
      { history: { ...input.history, opp_clock: -1 } },
      { history: { ...input.history, stm_rating: 0 } },
    ]) expect(humanPrediction({ ...input, ...changes }, candidates)).toBeUndefined();
    for (const invalid of [
      [], candidates.slice(0, -1),
      [{ ...candidates[0], uci: "e2e5" }, ...candidates.slice(1)],
      [{ ...candidates[0], uci: candidates[1].uci }, ...candidates.slice(1)],
      [{ ...candidates[0], evalCp: Number.NaN }, ...candidates.slice(1)],
      [{ ...candidates[0], rank: 2 }, ...candidates.slice(1)],
    ]) expect(humanPrediction(input, invalid)).toBeUndefined();
  });

  it("builds identical inputs before and after adding a played move and its evaluation", () => {
    const row = examples[4];
    const { candidates } = inputs(row);
    const before = humanFeatures(row.fen, row.history, candidates, counts);
    const history = { ...row.history, after: -900, played: 42, mistake: 1 };
    const changed = candidates.map((c) => ({ ...c, pv: ["a1b2"], mateMoves: 3 }));
    expect(humanFeatures(row.fen, history, changed, counts)).toEqual(before);
  });

  it("keys cached probabilities on pre-move fields and engine scores", async () => {
    const { loadHumanModel, humanPrediction } = await import("./human");
    await loadHumanModel();
    const { input, candidates } = inputs(examples[0]);
    const result = humanPrediction(input, candidates)!;
    const other = {
      ...input,
      evalCp: -10000,
      history: { ...input.history, played: 42, after: -900 },
    };
    expect(humanPrediction(other, candidates.map((m) => ({ ...m, pv: [] })))).toBe(result);
    const history = { ...input.history, stm_clock: 90 };
    expect(humanPrediction({ ...input, history }, candidates)?.moves).not.toEqual(result.moves);
    const search = [{ ...candidates[0], evalCp: 999 }, ...candidates.slice(1)];
    expect(humanPrediction(input, search)?.moves).not.toEqual(result.moves);
    expect(humanPrediction(input, candidates)).toBe(result);
    expect(Object.isFrozen(result.moves[0])).toBe(true);
  });
});
