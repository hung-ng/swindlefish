import { afterEach, describe, expect, it, vi } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { parsePgn } from "../lichess/pgn";
import { buildTimeline } from "../review/timeline";
import cases from "./goldensV5.json";
import checks from "./goldensV6.json";

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("compact policy integration", () => {
  it("adds pre-move predictions to eligible frames without changing the grade", async () => {
    vi.stubEnv("VITE_SWINDLEFISH_CURVE", "v6.1");
    const game = parsePgn(cases[0].pgn);
    const { ply, moves } = checks[0][0];
    const white = ply % 2 === 0;
    const search: Candidate[][] = [];
    search[ply] = moves.map((m, i) => ({
      ...m,
      rank: i + 1,
      isMate: Math.abs(m.evalCp) === 10000,
      pv: [m.uci],
    }));
    const load = async (policy: string) => {
      vi.resetModules();
      vi.stubEnv("VITE_SWINDLEFISH_POLICY", policy);
      const { prepareCurve } = await import("./winprob");
      await prepareCurve();
      return (await import("../review/pipeline")).assembleReview;
    };
    const baseline = (await load("baseline"))(game, white, search);
    expect(baseline.some((p) => p.likelyMoves)).toBe(false);
    const assemble = await load("human");
    const positions = assemble(game, white, search);
    expect(positions.map((p) => p.graded)).toEqual(baseline.map((p) => p.graded));
    expect(positions.map((p) => p.classification)).toEqual(baseline.map((p) => p.classification));
    const frames = buildTimeline({
      game,
      playerIsWhite: white,
      reviewed: { id: game.id, result: "win", initialClock: game.initialClock, positions },
    });
    const predicted = frames.filter((f) => f.likelyMoves);
    expect(predicted).toHaveLength(1);
    expect(predicted[0].ply).toBe(ply + 1);
    expect(predicted[0].likelyMoves).toHaveLength(moves.length);
    expect(predicted[0].mistakeRisk).toEqual(expect.any(Number));
    for (const other of [
      assemble(game, !white, search),
      assemble({ ...game, clockTagged: false }, white, search),
      assemble({ ...game, whiteRating: null }, white, search),
      assemble(game, white, []),
    ]) {
      expect(other.some((p) => p.likelyMoves || p.mistakeRisk !== undefined)).toBe(false);
    }
  });
});
