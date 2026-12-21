import { beforeAll, describe, expect, it, vi } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { assembleReview } from "../review/pipeline";
import { mistakeRisk } from "./mistake";
import { prepareCurve } from "./winprob";
import games from "./goldensV5.json";
import checks from "./goldensV6NNUE.json";

vi.mock("./curve", () => ({ ACTIVE_CURVE: "v6" }));
vi.mock("../engine/evaluator", () => ({ USE_NNUE: true }));
beforeAll(prepareCurve);

describe("risk with NNUE candidate searches", () => {
  for (const [i, game] of games.entries()) {
    it(`matches the NNUE risk fit for game ${i}`, () => {
      const rows = assembleReview(parsePgn(game.pgn), true, []);
      for (const { ply, risk, moves } of checks[i]) {
        const row = rows.find((r) => r.ply === ply + 1)!;
        const candidates = moves.map((m, j) => ({
          ...m,
          rank: j + 1,
          isMate: Math.abs(m.evalCp) === 10000,
          pv: [m.uci],
        }));
        expect(mistakeRisk(row.input, candidates)).toBeCloseTo(risk, 9);
      }
    });
  }
});
