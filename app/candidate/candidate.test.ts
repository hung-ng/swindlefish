import { afterEach, describe, expect, it, vi } from "vitest";
import type { Candidate } from "../src/engine/stockfish";
import type { ParsedGame } from "../src/lichess/pgn";
import { clockOffset, refine } from "./calibration";

const { trial } = vi.hoisted(() => ({
  trial: { risk: 0.25, moves: [
    { uci: "e2e4", san: "e4", probability: 0.7 },
    { uci: "d2d4", san: "d4", probability: 0.3 },
  ] },
}));
vi.mock("../src/model/movePrediction", () => ({
  prefetchMovePolicy: vi.fn(),
  movePrediction: () => trial,
}));

const lines: Candidate[] = trial.moves.map(({ uci }, i) => ({
  uci, pv: [uci], isMate: false, rank: i + 1, evalCp: -200 * i,
}));
const policy = { e2e4: 0.2, d2d4: 0.6, g1f3: 0.2 };
const game = {
  whiteRating: 1700, blackRating: 1820, clockTagged: true,
  positions: Array.from({ length: 12 }, (_, i) => ({ fen: "fen" + i, stmIsWhite: i % 2 === 0 })),
} as ParsedGame;
const input = {
  fen: "fen9", history: { stm_rating: 1820, opp_rating: 1700 },
  stmRating: 1820, oppRating: 1700, evalCp: 0, stmClock: 25, oppClock: 30,
};

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.resetModules();
});

describe("private clock adjustment", () => {
  it("limits the change to eligible turns and rewards extra time for either side", () => {
    const shift = (own: number, other: number, inc = 0, version = "v6.1", site = "lichess") =>
      clockOffset(version, site, { stm_clock: own, opp_clock: other, increment: inc });
    expect(shift(11, 10)).toBe(0);
    expect(shift(1, 13, 1)).toBe(0);
    expect(shift(1, 13, 0, "v6")).toBe(0);
    expect(shift(1, 13, 0, "v6.1", "chesscom")).toBe(0);
    expect(shift(0, 10)).toBeCloseTo(-0.18224380568503593, 12);
    expect(shift(10, 0)).toBeCloseTo(0.1518155349846814, 12);
    for (let s = 0; s < 10; s++) {
      expect(shift(s, 4)).toBeLessThan(shift(s + 1, 4));
      expect(shift(4, s)).toBeGreaterThan(shift(4, s + 1));
    }
  });
});

describe("private warning", () => {
  it("keeps unlisted mass for risk but conditions the display on the list", () => {
    const prediction = refine(trial, lines, policy);
    const z = 0.7272065256569555 * Math.log(1 / 3) - 0.7099051373887102
      + 1.1576146236231453 * Math.sqrt(0.2) + 1.0447051693315297 * Math.sqrt(0.6);
    expect(prediction.risk).toBeCloseTo(1 / (1 + Math.exp(-z)), 12);
    expect(prediction.moves[0].uci).toBe("d2d4");
    expect(prediction.moves[0].probability).toBeCloseTo(0.75, 12);
    expect(trial.moves[0].uci).toBe("e2e4");
  });

  it("preserves the trial when a policy is unusable", () => {
    expect(refine(trial, lines, { e2e4: 1 })).toBe(trial);
    expect(refine(trial, lines, { ...policy, d2d4: NaN })).toBe(trial);
    expect(refine(trial, lines, { e2e4: 0, d2d4: 0, g1f3: 1 })).toBe(trial);
    expect(refine(trial, lines, { e2e4: 0.5, d2d4: 0.2 })).toBe(trial);
  });

  it("reads only pre-move boards and both ratings in mover order", async () => {
    const { context } = await import("./bridge");
    expect(context(game, 9)).toEqual({
      history: game.positions.slice(2, 10).map((p) => p.fen), stm: 1820, opp: 1700,
    });
    expect(context(game, 2)?.history).toEqual(["fen0", "fen1", "fen2"]);
    expect(context(game, 0)).toBeUndefined();
    expect(context({ ...game, sourceSite: "chesscom" }, 2)).toBeUndefined();
    expect(context({ ...game, blackRating: null }, 2)).toBeUndefined();
    expect(context({ ...game, clockTagged: false }, 2)).toBeUndefined();
  });
});

class TestWorker {
  static last: TestWorker;
  constructor() { TestWorker.last = this; }
  postMessage = vi.fn();
  terminate = vi.fn();
  onmessage!: (event: { data: unknown }) => void;
}

async function start() {
  vi.useFakeTimers();
  vi.stubGlobal("document", { baseURI: "https://example.org/" });
  vi.stubGlobal("Worker", TestWorker);
  const api = await import("./bridge");
  const request = api.prefetchMovePolicy(game, 9);
  return { api, request, worker: TestWorker.last };
}

it("separates equal final boards reached through different histories and frees idle workers", async () => {
  const { api, request, worker } = await start();
  const x = api.context(game, 9)!;
  expect(worker.postMessage.mock.calls).toEqual([[{ id: 1, ...x }]]);
  worker.onmessage({ data: { id: 1, policy } });
  await request;
  expect(api.movePrediction(input, lines, game, 9)?.moves?.[0].uci).toBe("d2d4");
  expect(api.prediction(input, lines, { ...x, history: ["different", "fen9"] })).toBe(trial);
  expect(api.prediction(input, lines, { ...x, opp: 1900 })).toBe(trial);
  await vi.advanceTimersByTimeAsync(60000);
  expect(worker.terminate).toHaveBeenCalledOnce();
});

it("settles concurrent requests after a timeout and keeps the original estimate", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  const { api, request, worker } = await start();
  const second = api.prefetchMovePolicy(game, 10);
  await vi.advanceTimersByTimeAsync(15000);
  await Promise.all([request, second]);
  expect(worker.terminate).toHaveBeenCalledOnce();
  expect(api.movePrediction(input, lines, game, 9)).toBe(trial);
});

it("keeps a revisited opening while later searches fill the cache", async () => {
  const { api, request, worker } = await start();
  worker.onmessage({ data: { id: 1, policy } });
  await request;
  const opening = api.context(game, 9)!;
  worker.postMessage.mockImplementation(({ id }) => worker.onmessage({ data: { id, policy } }));
  for (let i = 1; i < 1024; ++i) {
    await api.prefetch({ ...opening, history: ["board" + i] });
  }
  await api.prefetch(opening);
  await api.prefetch({ ...opening, history: ["last"] });
  expect(worker.postMessage).toHaveBeenCalledTimes(1025);
  expect(api.movePrediction(input, lines, game, 9)?.moves?.[0].uci).toBe("d2d4");
  api.release();
});
