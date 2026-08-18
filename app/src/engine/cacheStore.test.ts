import { describe, expect, it } from "vitest";
import { MemoryCacheStore, NullCacheStore, SwappableCacheStore } from "./cacheStore";
import type { Candidate } from "./stockfish";

const candidates: Candidate[] = [
  { uci: "e2e4", pv: ["e2e4"], evalCp: 31, isMate: false, rank: 1 },
  { uci: "d2d4", pv: ["d2d4"], evalCp: 24, isMate: false, rank: 2 },
];

describe("MemoryCacheStore", () => {
  it("returns null for an unknown key", async () => {
    const store = new MemoryCacheStore();
    expect(await store.get("missing")).toBeNull();
  });

  it("round-trips a stored value", async () => {
    const store = new MemoryCacheStore();
    await store.set("k", candidates);
    expect(await store.get("k")).toEqual(candidates);
  });

  it("does not alias the caller's array", async () => {
    // A stored entry that shares an array with the caller could be mutated
    // after the fact, so a later reader would see a different result than the
    // engine produced.
    const store = new MemoryCacheStore();
    const mutable = [...candidates];
    await store.set("k", mutable);
    mutable.push({ uci: "g1f3", pv: ["g1f3"], evalCp: 20, isMate: false, rank: 3 });
    expect(await store.get("k")).toHaveLength(2);
  });
});

describe("NullCacheStore", () => {
  it("never returns a hit and accepts writes silently", async () => {
    // The degraded path when IndexedDB is unavailable: callers must not have to
    // branch on whether storage exists.
    const store = new NullCacheStore();
    await store.set("k", candidates);
    expect(await store.get("k")).toBeNull();
  });
});

describe("SwappableCacheStore", () => {
  it("serves from the backing store once it resolves", async () => {
    const backing = new MemoryCacheStore();
    await backing.set("k", candidates);

    const store = new SwappableCacheStore(Promise.resolve(backing));

    expect(await store.get("k")).toEqual(candidates);
  });

  it("does not lose a write issued before the backing store resolves", async () => {
    // Engines start before IndexedDB opens, so the first searches must not fall
    // into a gap where their results are silently dropped.
    const backing = new MemoryCacheStore();
    let release: (store: MemoryCacheStore) => void = () => {};
    const pending = new Promise<MemoryCacheStore>((resolve) => (release = resolve));

    const store = new SwappableCacheStore(pending);
    const write = store.set("k", candidates);
    release(backing);
    await write;

    expect(await backing.get("k")).toEqual(candidates);
  });

  it("degrades to a miss when the backing store fails to open", async () => {
    const store = new SwappableCacheStore(Promise.reject(new Error("no idb")));
    expect(await store.get("k")).toBeNull();
    await expect(store.set("k", candidates)).resolves.toBeUndefined();
  });
});
