import { describe, expect, it } from "vitest";
import type { ParsedGame } from "./lichess/pgn";
import {
  FRESH_FOR_MS,
  MAX_STORED_GAMES,
  SESSION_KEY,
  type SessionStorage,
  type StoredSession,
  isFresh,
  loadSession,
  saveSession,
} from "./session";

/** A minimal in-memory stand-in for `window.localStorage`. */
function fakeStorage(
  seed: Record<string, string> = {},
): SessionStorage & { data: Record<string, string> } {
  const data = { ...seed };
  return {
    data,
    getItem: (k) => (k in data ? data[k] : null),
    setItem: (k, v) => {
      data[k] = v;
    },
  };
}

function game(id: string): ParsedGame {
  return {
    id,
    white: "alice",
    black: "bob",
    whiteRating: 1500,
    blackRating: 1490,
    timeControl: "180+0",
    initialClock: 180,
    increment: 0,
    result: "1-0",
    ending: "resignation",
    playedAt: null,
    positions: [],
  };
}

function session(overrides: Partial<StoredSession> = {}): StoredSession {
  return {
    site: "lichess",
    username: "alice",
    games: [game("a")],
    fetchedAt: 1000,
    max: 30,
    ...overrides,
  };
}

describe("round trip", () => {
  it("restores exactly what was saved", () => {
    const storage = fakeStorage();
    saveSession(storage, session());
    expect(loadSession(storage)).toEqual(session());
  });

  it("writes under the documented key", () => {
    const storage = fakeStorage();
    saveSession(storage, session());
    expect(storage.data[SESSION_KEY]).toBeDefined();
  });

  it("restores only the account and fetch limit from a pre-history cache", () => {
    const storage = fakeStorage({ [SESSION_KEY]: JSON.stringify(session()) });
    expect(loadSession(storage)).toEqual(session({ games: [], fetchedAt: 0 }));
  });

  it("restores a cached bare TimeControl with a known zero increment", () => {
    const cached = session({
      games: [
        {
          ...game("bare"),
          timeControl: "600",
          initialClock: 600,
          increment: null,
        },
      ],
    });
    const storage = fakeStorage();
    saveSession(storage, cached);

    expect(loadSession(storage)?.games[0].increment).toBe(0);
  });
});

describe("loadSession is total", () => {
  it("returns null when nothing was stored", () => {
    expect(loadSession(fakeStorage())).toBeNull();
  });

  it("returns null for unparseable JSON", () => {
    expect(loadSession(fakeStorage({ [SESSION_KEY]: "{not json" }))).toBeNull();
  });

  it("returns null for JSON of the wrong shape", () => {
    // A stored value from an older build, or another app on the same origin.
    expect(loadSession(fakeStorage({ [SESSION_KEY]: '{"username":42}' }))).toBeNull();
  });

  it("returns null when games is not an array", () => {
    const bad = JSON.stringify({ ...session(), games: "nope" });
    expect(loadSession(fakeStorage({ [SESSION_KEY]: bad }))).toBeNull();
  });

  it("returns null when storage itself throws", () => {
    // Safari private mode and disabled-storage settings both throw on access
    // rather than returning null, so a working app must survive it.
    const throwing: SessionStorage = {
      getItem: () => {
        throw new Error("SecurityError");
      },
      setItem: () => {
        throw new Error("SecurityError");
      },
    };
    expect(loadSession(throwing)).toBeNull();
  });

  it("returns null when storage is unavailable", () => {
    expect(loadSession(undefined)).toBeNull();
  });
});

describe("saveSession is total", () => {
  it("swallows quota errors", () => {
    const full: SessionStorage = {
      getItem: () => null,
      setItem: () => {
        throw new Error("QuotaExceededError");
      },
    };
    expect(() => saveSession(full, session())).not.toThrow();
  });

  it("does nothing when storage is unavailable", () => {
    expect(() => saveSession(undefined, session())).not.toThrow();
  });

  it("caps the stored list at MAX_STORED_GAMES, keeping the newest", () => {
    // The in-memory list grows past the cap via "fetch more"; the cache stays
    // bounded so a heavy user cannot blow the origin's quota.
    const storage = fakeStorage();
    const many = Array.from({ length: 47 }, (_, i) => game(`g${i}`));
    saveSession(storage, session({ games: many }));

    const restored = loadSession(storage);
    expect(restored?.games).toHaveLength(MAX_STORED_GAMES);
    expect(restored?.games[0].id).toBe("g0");
    expect(restored?.games.at(-1)?.id).toBe(`g${MAX_STORED_GAMES - 1}`);
  });
});

describe("isFresh", () => {
  it("is fresh within the window", () => {
    expect(isFresh(session({ fetchedAt: 1000 }), 1000 + FRESH_FOR_MS - 1)).toBe(true);
  });

  it("is stale at and beyond the window", () => {
    expect(isFresh(session({ fetchedAt: 1000 }), 1000 + FRESH_FOR_MS)).toBe(false);
  });

  it("treats a future timestamp as fresh rather than stale", () => {
    // A clock that moved backwards should not force a refetch storm.
    expect(isFresh(session({ fetchedAt: 5000 }), 1000)).toBe(true);
  });
});
