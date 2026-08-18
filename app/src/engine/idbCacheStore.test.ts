import { describe, expect, it, vi } from "vitest";
import {
  DB_NAME,
  DB_VERSION,
  SEARCH_STORE_NAME,
  STORE_NAME,
  openCacheStore,
  upgradeSchema,
} from "./idbCacheStore";

describe("upgradeSchema", () => {
  it("keeps searches and deletes the abandoned variations store", () => {
    const createObjectStore = vi.fn();
    const deleteObjectStore = vi.fn();
    const db = {
      objectStoreNames: {
        contains: (name: string) => name === "variations",
      },
      createObjectStore,
      deleteObjectStore,
    } as unknown as IDBDatabase;

    upgradeSchema(db);

    expect(createObjectStore).toHaveBeenCalledWith(SEARCH_STORE_NAME);
    expect(deleteObjectStore).toHaveBeenCalledWith("variations");
  });

  it("does not recreate an existing store", () => {
    const createObjectStore = vi.fn();
    const db = {
      objectStoreNames: { contains: (name: string) => name === SEARCH_STORE_NAME },
      createObjectStore,
      deleteObjectStore: vi.fn(),
    } as unknown as IDBDatabase;

    upgradeSchema(db);

    expect(createObjectStore).not.toHaveBeenCalled();
  });
});

describe("openCacheStore", () => {
  it("falls back to a store that never hits when IndexedDB is absent", async () => {
    // Private browsing denies IndexedDB outright in some browsers. The review
    // must still work, just without persistence.
    const store = await openCacheStore(undefined);
    expect(await store.get("anything")).toBeNull();
    await expect(store.set("anything", [])).resolves.toBeUndefined();
  });

  it("falls back when opening the database fails", async () => {
    const factory = {
      open: () => {
        const request: Record<string, unknown> = { error: new Error("blocked") };
        // The browser dispatches asynchronously; mimic that so the handler is
        // attached before it fires.
        setTimeout(() => (request.onerror as () => void)?.(), 0);
        return request;
      },
    } as unknown as IDBFactory;

    const store = await openCacheStore(factory);
    expect(await store.get("anything")).toBeNull();
  });
});

describe("schema identity", () => {
  it("pins the database name, version and store name", () => {
    // Changing these silently orphans every user's cached searches.
    expect(DB_NAME).toBe("swindlefish-review");
    expect(DB_VERSION).toBe(3);
    expect(STORE_NAME).toBe("searches");
  });
});
