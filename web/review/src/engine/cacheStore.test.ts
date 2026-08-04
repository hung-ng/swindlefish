import { describe, expect, it } from "vitest";
import { MemoryCacheStore, NullCacheStore } from "./cacheStore";
import type { Candidate } from "./stockfish";

const candidates: Candidate[] = [
  { uci: "e2e4", evalCp: 31, rank: 1 },
  { uci: "d2d4", evalCp: 24, rank: 2 },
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
    mutable.push({ uci: "g1f3", evalCp: 20, rank: 3 });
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
