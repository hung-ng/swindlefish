import { describe, expect, it } from "vitest";
import { cacheKey } from "./cacheKey";
import { MemoryCacheStore, NullCacheStore, type CacheStore } from "./cacheStore";
import { readThrough } from "./stockfish";
import type { Candidate } from "./stockfish";

const FEN = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
const result: Candidate[] = [
  { uci: "e7e5", pv: ["e7e5"], evalCp: 18, isMate: false, rank: 1 },
];

/** Counts how many times a search actually ran. */
function countingSearch(value: Candidate[] = result) {
  let calls = 0;
  return {
    calls: () => calls,
    run: async () => {
      calls += 1;
      return value;
    },
  };
}

describe("readThrough", () => {
  it("runs the search and stores it on a miss", async () => {
    const store = new MemoryCacheStore();
    const search = countingSearch();
    const got = await readThrough(store, FEN, 20, search.run);

    expect(got).toEqual(result);
    expect(search.calls()).toBe(1);
    expect(await store.get(cacheKey(FEN, 20))).toEqual(result);
  });

  it("serves a stored entry without searching", async () => {
    const store = new MemoryCacheStore();
    await store.set(cacheKey(FEN, 20), result);
    const search = countingSearch();

    const got = await readThrough(store, FEN, 20, search.run);

    expect(got).toEqual(result);
    // The entire point: a stored position costs no engine time.
    expect(search.calls()).toBe(0);
  });

  it("does not serve a narrower entry to a caller needing candidates", async () => {
    // A multipv-1 entry has one candidate, so it cannot support `k`.
    const store = new MemoryCacheStore();
    await store.set(cacheKey(FEN, 1), result);
    const search = countingSearch();

    await readThrough(store, FEN, 20, search.run);

    expect(search.calls()).toBe(1);
  });

  it("does not store a failed search", async () => {
    // One transient failure must not poison this position permanently.
    const store = new MemoryCacheStore();
    const failing = async (): Promise<Candidate[]> => {
      throw new Error("search failed");
    };

    await expect(readThrough(store, FEN, 20, failing)).rejects.toThrow("search failed");
    expect(await store.get(cacheKey(FEN, 20))).toBeNull();
  });

  it("still returns a result when the store throws on read", async () => {
    // A broken store degrades to searching, never to a broken review.
    const broken: CacheStore = {
      get: async () => {
        throw new Error("idb unavailable");
      },
      set: async () => {},
    };
    const search = countingSearch();

    expect(await readThrough(broken, FEN, 20, search.run)).toEqual(result);
    expect(search.calls()).toBe(1);
  });

  it("still returns a result when the store throws on write", async () => {
    const broken: CacheStore = {
      get: async () => null,
      set: async () => {
        throw new Error("quota exceeded");
      },
    };
    const search = countingSearch();

    expect(await readThrough(broken, FEN, 20, search.run)).toEqual(result);
    expect(search.calls()).toBe(1);
  });

  it("searches every time against a null store", async () => {
    const store = new NullCacheStore();
    const search = countingSearch();

    await readThrough(store, FEN, 20, search.run);
    await readThrough(store, FEN, 20, search.run);

    expect(search.calls()).toBe(2);
  });

  it("matches a position reached at a different move number", async () => {
    const store = new MemoryCacheStore();
    const search = countingSearch();
    await readThrough(store, FEN, 20, search.run);

    const transposed = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 9 41";
    await readThrough(store, transposed, 20, search.run);

    expect(search.calls()).toBe(1);
  });
});
