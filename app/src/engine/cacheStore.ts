import type { Candidate } from "./stockfish";

/**
 * Somewhere completed searches can be kept.
 *
 * Asynchronous because the real implementation is IndexedDB. Kept deliberately
 * small — get and set over an opaque string key — so the pool does not depend on
 * the storage technology, and so tests can run under vitest's node environment
 * where no IndexedDB exists.
 *
 * `stockfish.ts` imports `CacheStore` from here while this file imports
 * `Candidate` from there. That circle is safe only because the `Candidate`
 * direction is `import type`, which TypeScript erases at compile time. Do not
 * turn it into a value import, and do not move value exports into this file.
 */
export interface CacheStore {
  get(key: string): Promise<Candidate[] | null>;
  set(key: string, value: Candidate[]): Promise<void>;
}

/** In-process store. Used in tests and as the pool's default. */
export class MemoryCacheStore implements CacheStore {
  private entries = new Map<string, Candidate[]>();

  async get(key: string): Promise<Candidate[] | null> {
    const hit = this.entries.get(key);
    return hit
      ? hit.map((candidate) => ({ ...candidate, pv: [...candidate.pv] }))
      : null;
  }

  async set(key: string, value: Candidate[]): Promise<void> {
    // Copied on the way in as well as out: the caller keeps its own reference,
    // and a later mutation there must not rewrite history here.
    this.entries.set(
      key,
      value.map((candidate) => ({ ...candidate, pv: [...candidate.pv] })),
    );
  }

  get size(): number {
    return this.entries.size;
  }
}

/**
 * A store that remembers nothing.
 *
 * The fallback when IndexedDB is blocked, full, or absent — private browsing
 * denies it outright in some browsers. Reviews still work; they are just as slow
 * as they are today.
 */
export class NullCacheStore implements CacheStore {
  // Parameters are declared but unused: omitting them satisfies `implements
  // CacheStore` but not a direct call, so callers passing arguments would fail
  // to typecheck against the concrete class.
  async get(_key: string): Promise<Candidate[] | null> {
    return null;
  }

  async set(_key: string, _value: Candidate[]): Promise<void> {
    // Intentionally empty.
  }
}

/**
 * A store that is usable before its backing store exists.
 *
 * Engines are spawned synchronously so their two seconds of wasm startup hide
 * behind the network call that fetches games, but opening IndexedDB is
 * asynchronous. Rather than delaying one for the other, the pool is built with
 * this immediately and the real store is awaited per operation.
 *
 * Awaiting inside `get`/`set` rather than buffering keeps ordering simple: an
 * early write completes once the backing store is ready, and nothing is dropped.
 * A backing store that never opens degrades every operation to a miss.
 */
export class SwappableCacheStore implements CacheStore {
  private backing: Promise<CacheStore>;

  constructor(backing: Promise<CacheStore>) {
    // Absorbed here so a rejection cannot surface as an unhandled rejection.
    this.backing = backing.catch(() => new NullCacheStore());
  }

  async get(key: string): Promise<Candidate[] | null> {
    return (await this.backing).get(key);
  }

  async set(key: string, value: Candidate[]): Promise<void> {
    return (await this.backing).set(key, value);
  }
}
