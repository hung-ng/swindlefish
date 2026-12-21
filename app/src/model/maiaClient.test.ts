import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Candidate } from "../engine/stockfish";
import examples from "./humanGoldens.json";

const { fen, history, moves, san } = examples[0];
const input = {
  fen,
  history,
  stmRating: history.stm_rating,
  oppRating: history.opp_rating,
  stmClock: history.stm_clock,
  oppClock: history.opp_clock,
  evalCp: moves[0].evalCp,
};
const candidates: Candidate[] = moves.map((move, i) => ({
  ...move,
  rank: i + 1,
  isMate: false,
  pv: [move.uci],
}));

class TestWorker {
  static last: TestWorker;
  postMessage = vi.fn();
  terminate = vi.fn();
  onmessage!: (event: { data: unknown }) => void;
  onerror!: (event: { message: string }) => void;
  constructor(readonly url: URL) {
    TestWorker.last = this;
  }
}

beforeEach(() => {
  vi.resetModules();
  vi.stubEnv("VITE_SWINDLEFISH_POLICY", "maia");
  vi.stubGlobal("document", { baseURI: "http://example.org/" });
  vi.stubGlobal("Worker", TestWorker);
  vi.spyOn(console, "warn").mockImplementation(() => {});
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

async function start() {
  const api = await import("./movePrediction");
  await api.prepareMovePrediction();
  vi.useFakeTimers();
  const request = api.prefetchMovePolicy(fen, history.stm_rating);
  return { api, request, worker: TestWorker.last };
}

describe("private Maia worker", () => {
  it("sends only the current board and rating, normalizes on the search, and releases the worker", async () => {
    const { api, request, worker } = await start();
    expect(worker.url.pathname).toBe("/maia/worker.mjs");
    expect(worker.postMessage.mock.calls).toEqual([[{ id: 1, fen, rating: history.stm_rating }]]);
    const policy = Object.fromEntries(
      moves.map((m, i) => [m.uci, i === 1 ? 0.3 : i === 0 ? 0.1 : 0]),
    );
    worker.onmessage({ data: { id: 1, policy } });
    await request;
    const result = api.movePrediction(input, candidates)!;
    expect(result.moves![0]).toMatchObject({ uci: moves[1].uci, san: san[1] });
    expect(result.moves![0].probability).toBeCloseTo(0.75, 12);
    expect(result.risk).toBeGreaterThanOrEqual(0);
    expect(result.risk).toBeLessThanOrEqual(1);
    expect(api.movePrediction(input, candidates.slice(0, -1))).toBeUndefined();
    expect(
      api.movePrediction({ ...input, history: { ...history, opp_clock: NaN } }, candidates),
    ).toBeUndefined();
    await api.prefetchMovePolicy(fen, history.stm_rating);
    expect(worker.postMessage).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(60_000);
    expect(worker.terminate).toHaveBeenCalledOnce();
    expect(api.movePrediction(input, candidates)).toBe(result);
  });

  it("keeps an opening retrieved just before filling the cache with later moves", async () => {
    const { api, request, worker } = await start();
    const policy = Object.fromEntries(moves.map((m) => [m.uci, 1]));
    worker.onmessage({ data: { id: 1, policy } });
    await request;
    for (let id = 2; id <= 1025; id++) {
      if (id === 1025) await api.prefetchMovePolicy(fen, history.stm_rating);
      const pending = api.prefetchMovePolicy("other" + id, history.stm_rating);
      worker.onmessage({ data: { id, policy } });
      await pending;
    }
    expect(api.movePrediction(input, candidates)?.moves).toHaveLength(moves.length);
  });

  it.each(["crash", "timeout", "no weights"])(
    "keeps standard risk and releases all callers after %s",
    async (failure) => {
      const { api, request, worker } = await start();
      const second = api.prefetchMovePolicy(fen, history.stm_rating + 200);
      if (failure === "crash") worker.onerror({ message: "worker crashed" });
      else if (failure === "timeout") vi.advanceTimersByTime(15_000);
      else worker.onmessage({ data: { id: 1, error: "missing network" } });
      await Promise.all([request, second]);
      expect(worker.terminate).toHaveBeenCalledOnce();
      expect(vi.getTimerCount()).toBe(0);
      expect(api.movePrediction(input, candidates)).toEqual({ risk: expect.any(Number) });
      await api.prefetchMovePolicy(fen, history.stm_rating);
      expect(worker.postMessage).toHaveBeenCalledTimes(2);
      expect(console.warn).toHaveBeenCalledOnce();
    },
  );

  it("ignores late messages and falls back if candidate weights are missing", async () => {
    const { api, request, worker } = await start();
    worker.onmessage({ data: { id: 1000, error: "late" } });
    worker.onmessage({ data: { id: 1, policy: { [moves[0].uci]: 0.6 } } });
    await request;
    expect(api.movePrediction(input, candidates)).toEqual({ risk: expect.any(Number) });
    expect(api.prefetchMovePolicy(fen, null)).toBeUndefined();
    vi.advanceTimersByTime(60_000);
  });
});
