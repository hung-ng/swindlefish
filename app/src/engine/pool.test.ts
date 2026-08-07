import { describe, expect, it } from "vitest";
import { defaultPoolPlan, defaultPoolSize, threadsAvailable } from "./stockfish";

/**
 * The pool's scheduling logic, exercised against fake engines.
 *
 * `EnginePool` itself constructs real `Worker`s, which do not exist under
 * vitest's node environment — so the checkout/return logic is reproduced here
 * against the same contract. What is being pinned is the behaviour that makes
 * pooling safe: every position is served exactly once, no engine runs two
 * searches at a time, and results come back matched to the fen that asked for
 * them.
 */

interface FakeEngine {
  analyse(fen: string): Promise<string>;
  concurrentCalls: number;
  peak: number;
}

function fakeEngine(id: number, delayFor: (fen: string) => number): FakeEngine {
  const engine: FakeEngine = {
    concurrentCalls: 0,
    peak: 0,
    async analyse(fen: string) {
      engine.concurrentCalls += 1;
      engine.peak = Math.max(engine.peak, engine.concurrentCalls);
      await new Promise((resolve) => setTimeout(resolve, delayFor(fen)));
      engine.concurrentCalls -= 1;
      return `${fen}@${id}`;
    },
  };
  return engine;
}

/** Mirrors EnginePool.acquire/release over an injected engine list. */
function poolOver(engines: FakeEngine[]) {
  const idle = [...engines];
  const waiting: Array<(engine: FakeEngine) => void> = [];

  const acquire = (): Promise<FakeEngine> => {
    const free = idle.pop();
    if (free) return Promise.resolve(free);
    return new Promise((resolve) => waiting.push(resolve));
  };
  const release = (engine: FakeEngine) => {
    const next = waiting.shift();
    if (next) next(engine);
    else idle.push(engine);
  };

  return {
    async analyse(fen: string): Promise<string> {
      const engine = await acquire();
      try {
        return await engine.analyse(fen);
      } finally {
        release(engine);
      }
    },
    idleCount: () => idle.length,
  };
}

describe("EnginePool scheduling", () => {
  it("never runs two searches on one engine at a time", async () => {
    const engines = [1, 2, 3].map((id) => fakeEngine(id, (fen) => fen.length % 7));
    const pool = poolOver(engines);
    await Promise.all(["a", "bb", "ccc", "dddd", "eeeee", "ffffff"].map((f) => pool.analyse(f)));
    // The per-engine one-at-a-time invariant still holds; only the number of
    // engines changed.
    for (const engine of engines) expect(engine.peak).toBe(1);
  });

  it("returns each result to the caller that asked for it", async () => {
    const engines = [1, 2].map((id) => fakeEngine(id, (fen) => (fen === "slow" ? 20 : 1)));
    const pool = poolOver(engines);
    const fens = ["slow", "fast", "other", "last"];
    const results = await Promise.all(fens.map((f) => pool.analyse(f)));
    // Out-of-order completion must not shuffle results between callers.
    expect(results.map((r) => r.split("@")[0])).toEqual(fens);
  });

  it("queues callers that arrive while every engine is busy", async () => {
    const engines = [fakeEngine(1, () => 5)];
    const pool = poolOver(engines);
    const results = await Promise.all(["x", "y", "z"].map((f) => pool.analyse(f)));
    expect(results).toEqual(["x@1", "y@1", "z@1"]);
    expect(engines[0].peak).toBe(1);
  });

  it("returns every engine to idle once work drains", async () => {
    const engines = [1, 2, 3].map((id) => fakeEngine(id, () => 1));
    const pool = poolOver(engines);
    await Promise.all(["a", "b", "c", "d", "e"].map((f) => pool.analyse(f)));
    // A leaked engine would shrink the pool silently on the next game.
    expect(pool.idleCount()).toBe(3);
  });

  it("frees the engine even when a search rejects", async () => {
    const failing: FakeEngine = {
      concurrentCalls: 0,
      peak: 0,
      analyse: async () => {
        throw new Error("search failed");
      },
    };
    const pool = poolOver([failing]);
    await expect(pool.analyse("a")).rejects.toThrow("search failed");
    expect(pool.idleCount()).toBe(1);
  });
});

/**
 * In-flight collapsing, over the same checkout logic.
 *
 * Mirrors `EnginePool.inFlight`: entries are held only while a search is
 * running, so two callers racing for the same position share one search. They
 * leave as soon as it settles — *remembering* a finished search is the
 * `CacheStore`'s job now, and is covered by `persistence.test.ts`.
 *
 * Sound only because `Engine.analyse` sends `ucinewgame` — a result that
 * depended on its engine's history could not be replayed to a later caller.
 */
function cachingPoolOver(engines: FakeEngine[]) {
  const inner = poolOver(engines);
  const inFlight = new Map<string, Promise<string>>();
  return {
    analyse(fen: string): Promise<string> {
      const pending = inFlight.get(fen);
      if (pending) return pending;
      const search = inner.analyse(fen).then((value) => {
        inFlight.delete(fen);
        return value;
      });
      inFlight.set(fen, search);
      search.catch(() => inFlight.delete(fen));
      return search;
    },
    inFlightCount: () => inFlight.size,
  };
}

describe("EnginePool in-flight collapsing", () => {
  it("drains in-flight entries once their searches settle", async () => {
    let searches = 0;
    const engine: FakeEngine = {
      concurrentCalls: 0,
      peak: 0,
      analyse: async (fen: string) => {
        searches += 1;
        return `${fen}!`;
      },
    };
    const pool = cachingPoolOver([engine]);
    await pool.analyse("a");
    await pool.analyse("a");
    await pool.analyse("b");
    // Sequential awaits never overlap, so nothing is collapsed and each call
    // searches. Repeat suppression across time is the store's job, not this
    // map's — see `persistence.test.ts`.
    expect(searches).toBe(3);
    // A leaked entry would wrongly collapse a later, unrelated caller onto a
    // settled promise.
    expect(pool.inFlightCount()).toBe(0);
  });

  it("shares one search between callers that race for the same position", async () => {
    let searches = 0;
    const engine: FakeEngine = {
      concurrentCalls: 0,
      peak: 0,
      analyse: async (fen: string) => {
        searches += 1;
        await new Promise((resolve) => setTimeout(resolve, 5));
        return `${fen}!`;
      },
    };
    const pool = cachingPoolOver([engine]);
    // Both arrive before the first finishes; caching the promise (not the
    // result) is what collapses them into one search.
    const [a, b] = await Promise.all([pool.analyse("x"), pool.analyse("x")]);
    expect(searches).toBe(1);
    expect(a).toBe(b);
  });

  it("does not remember a failed search", async () => {
    let attempt = 0;
    const engine: FakeEngine = {
      concurrentCalls: 0,
      peak: 0,
      analyse: async (fen: string) => {
        attempt += 1;
        if (attempt === 1) throw new Error("transient");
        return `${fen}!`;
      },
    };
    const pool = cachingPoolOver([engine]);
    await expect(pool.analyse("a")).rejects.toThrow("transient");
    // A poisoned entry would make one transient failure permanent.
    await expect(pool.analyse("a")).resolves.toBe("a!");
    expect(pool.inFlightCount()).toBe(0);
  });
});

describe("pool sizing", () => {
  it("never returns a size below one", () => {
    expect(defaultPoolSize()).toBeGreaterThanOrEqual(1);
  });

  it("falls back to single-threaded engines without cross-origin isolation", () => {
    // vitest's environment is not cross-origin isolated, which is exactly the
    // case a plain static host presents.
    expect(threadsAvailable()).toBe(false);
    expect(defaultPoolPlan().threadsEach).toBe(1);
  });

  it("plans at least one engine", () => {
    expect(defaultPoolPlan().engines).toBeGreaterThanOrEqual(1);
  });
});
