import { NullCacheStore, type CacheStore } from "./cacheStore";
import type { Candidate } from "./stockfish";

export const DB_NAME = "swindlefish-review";
export const DB_VERSION = 3;
export const SEARCH_STORE_NAME = "searches";
const LEGACY_VARIATION_STORE_NAME = "variations";
/** Compatibility alias for existing engine-cache consumers. */
export const STORE_NAME = SEARCH_STORE_NAME;

/**
 * Create the object store on first open.
 *
 * A plain key-value store: keys already carry engine identity, width and
 * position (`cacheKey`), so no indexes are needed — every access is a point
 * lookup. Values are `Candidate[]`, which the structured clone algorithm stores
 * directly without serialisation.
 *
 * There is deliberately no eviction policy. A search result is a few hundred
 * bytes and a heavy user accumulates tens of thousands, which is small against
 * any browser's quota. If that changes, the fix is an `insertedAt` index and a
 * trim pass, not a smaller cache.
 */
export function upgradeSchema(db: IDBDatabase): void {
  if (!db.objectStoreNames.contains(SEARCH_STORE_NAME)) {
    db.createObjectStore(SEARCH_STORE_NAME);
  }
  if (db.objectStoreNames.contains(LEGACY_VARIATION_STORE_NAME)) {
    db.deleteObjectStore(LEGACY_VARIATION_STORE_NAME);
  }
}

/** Promisify one IDBRequest. */
function promisify<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

class IdbCacheStore implements CacheStore {
  constructor(private db: IDBDatabase) {}

  async get(key: string): Promise<Candidate[] | null> {
    const tx = this.db.transaction(STORE_NAME, "readonly");
    const value = await promisify<Candidate[] | undefined>(
      tx.objectStore(STORE_NAME).get(key),
    );
    return value ?? null;
  }

  async set(key: string, value: Candidate[]): Promise<void> {
    const tx = this.db.transaction(STORE_NAME, "readwrite");
    await promisify(tx.objectStore(STORE_NAME).put(value, key));
  }
}

/**
 * Open the persistent store, or fall back to one that remembers nothing.
 *
 * Never rejects. IndexedDB is unavailable in some private-browsing modes and can
 * fail on quota or a version conflict with another open tab; none of those is a
 * reason to fail a review, so every failure degrades to `NullCacheStore` and the
 * app behaves exactly as it did before persistence.
 *
 * @param factory Injected for tests. Defaults to the page's `indexedDB`.
 */
export async function openCacheStore(
  factory: IDBFactory | undefined = globalThis.indexedDB,
): Promise<CacheStore> {
  if (!factory) return new NullCacheStore();

  try {
    const db = await new Promise<IDBDatabase>((resolve, reject) => {
      const request = factory.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = () => upgradeSchema(request.result);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error ?? new Error("indexedDB open failed"));
      request.onblocked = () => reject(new Error("indexedDB blocked"));
    });
    return new IdbCacheStore(db);
  } catch {
    return new NullCacheStore();
  }
}
