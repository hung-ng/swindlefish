import { act, renderHook, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ParsedGame } from "./lichess/pgn";
import { parsePgn } from "./lichess/pgn";
import { EngineFailure } from "./engine/failure";
import { FRESH_FOR_MS, SESSION_KEY, loadSession, saveSession, type StoredSession } from "./session";
import { PAGE_SIZE, useReview } from "./useReview";

// Both fetchers are module bindings in `useReview`, so they are stubbed here.
vi.mock("./lichess/api", () => ({ fetchRecentGames: vi.fn() }));
vi.mock("./chesscom/api", () => ({ fetchRecentGames: vi.fn() }));
// The engine pool spawns wasm workers, which jsdom cannot run.
const pool = vi.hoisted(() => ({ create: vi.fn(), analyse: vi.fn(), dispose: vi.fn() }));
vi.mock("./engine/stockfish", () => ({
  EnginePool: class {
    constructor() { pool.create(); }
    analyse = pool.analyse;
    dispose = pool.dispose;
    size = 1;
  },
  defaultPoolPlan: () => ({ workers: 1, threadsPerWorker: 1 }),
}));
vi.mock("./engine/idbCacheStore", () => ({ openCacheStore: () => Promise.resolve(null) }));

import { fetchRecentGames as fetchLichess } from "./lichess/api";

const mockFetch = vi.mocked(fetchLichess);

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: Error) => void;
  const promise = new Promise<T>((accept, fail) => {
    resolve = accept;
    reject = fail;
  });
  return { promise, resolve, reject };
}

function game(id: string, white = "alice"): ParsedGame {
  return {
    id,
    white,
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

function games(count: number): ParsedGame[] {
  return Array.from({ length: count }, (_, i) => game(`g${i}`));
}

function gameWithClocks(tag = ""): ParsedGame {
  return parsePgn(`[White "alice"]
[Black "bob"]
[TimeControl "60+0"]
[Result "1-0"]

1. e4 { [%clk 0:01:00] ${tag} } e5 { [%clk 0:00:58] ${tag} } 1-0`);
}

function seedSession(overrides: Partial<StoredSession> = {}): void {
  const session: StoredSession = {
    site: "lichess",
    username: "alice",
    games: games(30),
    fetchedAt: Date.now(),
    max: 30,
    ...overrides,
  };
  saveSession(window.localStorage, session);
}

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
  mockFetch.mockReset();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("startup restore", () => {
  it.each(["", "[%eval 0.2]"])("discards a stopped engine and retries with a new pool (%s)", async (tag) => {
    const entry = gameWithClocks(tag);
    seedSession({ games: [entry] });
    pool.create.mockClear();
    pool.dispose.mockClear();
    pool.analyse.mockReset().mockRejectedValueOnce(new EngineFailure("NNUE failed"));
    const { result } = renderHook(() => useReview());
    await act(() => result.current.review(entry));
    expect(result.current.phase).toBe("picking");
    expect(result.current.error).toBe("NNUE failed");
    expect(result.current.reviewed).toBeNull();
    expect(result.current.progress).toBeNull();
    expect(pool.dispose).toHaveBeenCalledOnce();
    expect(pool.analyse).toHaveBeenCalledOnce();
    pool.analyse.mockResolvedValue([]);
    await act(() => result.current.review(entry));
    expect(pool.create).toHaveBeenCalledTimes(2);
    expect(result.current.phase).toBe("done");
    expect(result.current.error).toBeNull();
  });

  it("shares the game engine with interactive analysis", async () => {
    seedSession();
    pool.create.mockClear();
    pool.analyse.mockResolvedValue([]);
    const { result } = renderHook(() => useReview());

    await act(() => result.current.review(game("g0")));
    await result.current.analyser.analyse("position", 3, "interactive");

    expect(pool.analyse).toHaveBeenCalledWith("position", 3, "interactive");
    expect(pool.create).toHaveBeenCalledOnce();
  });

  it("uses the requested site without fetching until a username is entered", () => {
    window.history.replaceState(null, "", "/?site=chesscom");
    const { result } = renderHook(() => useReview());
    expect(result.current.site).toBe("chesscom");
    expect(result.current.username).toBe("");
    expect(result.current.games).toEqual([]);
    expect(result.current.phase).toBe("idle");
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("refetches an old game list even inside the freshness window", async () => {
    seedSession();
    const stale = JSON.parse(window.localStorage.getItem(SESSION_KEY)!);
    delete stale.schema;
    window.localStorage.setItem(SESSION_KEY, JSON.stringify(stale));
    mockFetch.mockResolvedValue(games(4));
    const { result } = renderHook(() => useReview());
    expect(result.current.username).toBe("alice");
    expect(result.current.games).toEqual([]);
    await waitFor(() => expect(result.current.games).toHaveLength(4));
    expect(mockFetch).toHaveBeenCalledOnce();
  });

  it("restores a fresh session without touching the network", async () => {
    seedSession();
    const { result } = renderHook(() => useReview());

    expect(result.current.username).toBe("alice");
    expect(result.current.games).toHaveLength(30);
    expect(result.current.phase).toBe("picking");
    // The whole point of the freshness window: reload-spam costs nothing.
    await act(async () => {});
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("shows a stale list immediately and replaces it from the network", async () => {
    seedSession({ fetchedAt: Date.now() - FRESH_FOR_MS - 1 });
    mockFetch.mockResolvedValue(games(5));
    const { result } = renderHook(() => useReview());

    // Cached games are on screen before the fetch resolves.
    expect(result.current.games).toHaveLength(30);
    expect(result.current.phase).toBe("picking");

    await waitFor(() => expect(result.current.games).toHaveLength(5));
    expect(mockFetch).toHaveBeenCalledWith("alice", 30);
  });

  it("keeps the cached list when a background refetch fails", async () => {
    seedSession({ fetchedAt: Date.now() - FRESH_FOR_MS - 1 });
    mockFetch.mockRejectedValue(new Error("Lichess is rate-limiting"));
    const { result } = renderHook(() => useReview());

    await waitFor(() => expect(result.current.error).toMatch(/rate-limiting/));
    // A failed refresh must not empty a list the user can still use.
    expect(result.current.games).toHaveLength(30);
    expect(result.current.phase).toBe("picking");
  });

  it("automatically fetches and opens a shared game URL without a cache", async () => {
    window.history.replaceState(
      null,
      "",
      "/?site=lichess&user=bob&page=4&game=g31",
    );
    mockFetch.mockResolvedValue(games(40));

    const { result } = renderHook(() => useReview(), { wrapper: StrictMode });

    expect(result.current.username).toBe("bob");
    expect(result.current.site).toBe("lichess");
    await waitFor(() => expect(result.current.current?.id).toBe("g31"));
    expect(mockFetch).toHaveBeenCalledWith("bob", 40);
    expect(mockFetch).toHaveBeenCalledOnce();
    expect(result.current.page).toBe(3);
  });

  it("uses a matching cached account and shared page without refetching", async () => {
    seedSession({ games: games(30) });
    window.history.replaceState(
      null,
      "",
      "/?site=lichess&user=alice&page=2",
    );

    const { result } = renderHook(() => useReview());

    expect(result.current.page).toBe(1);
    expect(result.current.pageGames[0].id).toBe("g10");
    await act(async () => {});
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("refetches when the stored max covers a shared page but the capped cache does not", async () => {
    seedSession({ games: games(30), max: 60 });
    window.history.replaceState(
      null,
      "",
      "/?site=lichess&user=alice&page=6&game=g51",
    );
    mockFetch.mockResolvedValue(games(60));

    const { result } = renderHook(() => useReview());

    await waitFor(() => expect(result.current.pageGames[0]?.id).toBe("g50"));
    await waitFor(() => expect(result.current.current?.id).toBe("g51"));
    expect(result.current.error).toBeNull();
    expect(mockFetch).toHaveBeenCalledWith("alice", 60);
    expect(result.current.page).toBe(5);
  });
});

describe("URL navigation", () => {
  it("writes a successful account fetch and page change to history", async () => {
    mockFetch.mockResolvedValue(games(30));
    const { result } = renderHook(() => useReview());

    await act(() => result.current.loadAccount({ site: "lichess", username: "alice" }));
    expect(window.location.search).toBe("?site=lichess&user=alice");

    act(() => result.current.setPage(1));
    expect(window.location.search).toBe("?site=lichess&user=alice&page=2");
  });

  it("adds a game while reviewing and removes it when returning", async () => {
    seedSession();
    const { result } = renderHook(() => useReview());

    await act(async () => result.current.review(result.current.games[11]));
    expect(window.location.search).toBe(
      "?site=lichess&user=alice&game=g11",
    );

    act(() => result.current.backToPicker());
    await waitFor(() => expect(result.current.current).toBeNull());
    await waitFor(() => expect(window.location.search).not.toContain("game="));
  });

  it("restores picker pages from browser navigation", async () => {
    seedSession();
    const { result } = renderHook(() => useReview());

    window.history.replaceState(
      { swindlefish: "picker" },
      "",
      "/?site=lichess&user=alice&page=3",
    );
    act(() => window.dispatchEvent(new PopStateEvent("popstate")));

    await waitFor(() => expect(result.current.page).toBe(2));
    expect(result.current.pageGames[0].id).toBe("g20");
  });
});

describe("pagination", () => {
  it("slices the list into pages of PAGE_SIZE", () => {
    seedSession({ games: games(30) });
    const { result } = renderHook(() => useReview());

    expect(result.current.pageCount).toBe(3);
    expect(result.current.pageGames).toHaveLength(PAGE_SIZE);
    expect(result.current.pageGames[0].id).toBe("g0");

    act(() => result.current.setPage(2));
    expect(result.current.pageGames[0].id).toBe("g20");
  });

  it("gives a short final page its remainder", () => {
    seedSession({ games: games(23) });
    const { result } = renderHook(() => useReview());

    expect(result.current.pageCount).toBe(3);
    act(() => result.current.setPage(2));
    expect(result.current.pageGames).toHaveLength(3);
  });

  it("reports one page for an empty list rather than zero", () => {
    const { result } = renderHook(() => useReview());
    expect(result.current.pageCount).toBe(1);
    expect(result.current.pageGames).toEqual([]);
  });
});

describe("fetchMore", () => {
  it("keeps the current page when the larger request returns no games", async () => {
    seedSession();
    const { result } = renderHook(() => useReview());
    act(() => result.current.setPage(2));
    mockFetch.mockResolvedValueOnce([]);

    await act(() => result.current.fetchMore());

    expect(result.current.pageGames[0].id).toBe("g20");
    expect(result.current.isFetchingMore).toBe(false);
    expect(result.current.error).toMatch(/No games with clocks/);
    expect(loadSession(window.localStorage)?.max).toBe(30);
  });

  it("requests a larger window and keeps the page in place", async () => {
    seedSession({ games: games(30), max: 30 });
    mockFetch.mockResolvedValue(games(60));
    const { result } = renderHook(() => useReview());

    act(() => result.current.setPage(2));
    await act(async () => {
      await result.current.fetchMore();
    });

    expect(mockFetch).toHaveBeenCalledWith("alice", 60);
    expect(result.current.games).toHaveLength(60);
    expect(result.current.pageCount).toBe(6);
    // The newest games keep their positions, so the visible page must not jump.
    expect(result.current.page).toBe(2);
    expect(result.current.pageGames[0].id).toBe("g20");
  });

  it("replaces rather than appends, so games never duplicate", async () => {
    seedSession({ games: games(30), max: 30 });
    mockFetch.mockResolvedValue(games(60));
    const { result } = renderHook(() => useReview());

    await act(async () => {
      await result.current.fetchMore();
    });

    const ids = result.current.games.map((g) => g.id);
    expect(new Set(ids).size).toBe(ids.length);
  });
});

describe("backToPicker", () => {
  it("keeps the game list and page while clearing reviewed state", async () => {
    seedSession({ games: games(30) });
    const { result } = renderHook(() => useReview());

    act(() => result.current.setPage(1));
    await act(async () => {
      await result.current.review(game("g11"));
    });
    act(() => result.current.backToPicker());

    // The bug this fixes: leaving a board used to empty the picker.
    expect(result.current.games).toHaveLength(30);
    expect(result.current.page).toBe(1);
    expect(result.current.phase).toBe("picking");
    // 018 §5.3 — reviewed state must not survive leaving the game.
    expect(result.current.current).toBeNull();
    expect(result.current.reviewed).toBeNull();
    expect(result.current.progress).toBeNull();
  });
});

describe("account changes and background refresh", () => {
  it("keeps the active account when a replacement fetch fails", async () => {
    seedSession({ username: "alice", games: games(30) });
    mockFetch.mockRejectedValue(new Error("Lichess is rate-limiting"));
    const { result } = renderHook(() => useReview());

    let loaded = true;
    await act(async () => {
      loaded = await result.current.loadAccount({
        site: "lichess",
        username: "bob",
      });
    });

    expect(loaded).toBe(false);
    expect(result.current.username).toBe("alice");
    expect(result.current.games).toHaveLength(30);
    expect(result.current.phase).toBe("picking");
    expect(result.current.error).toMatch(/rate-limiting/);
  });

  it("keeps the active account when a replacement has no games", async () => {
    seedSession({ username: "alice", games: games(30) });
    mockFetch.mockResolvedValue([]);
    const { result } = renderHook(() => useReview());

    await act(async () => {
      expect(
        await result.current.loadAccount({ site: "lichess", username: "bob" }),
      ).toBe(false);
    });

    expect(result.current.username).toBe("alice");
    expect(result.current.games).toHaveLength(30);
    expect(result.current.error).toMatch(/No games with clocks found for "bob"/);
  });

  it("replaces the active account only after a successful fetch", async () => {
    seedSession({ username: "alice", games: games(30) });
    mockFetch.mockResolvedValue([game("bob-1", "bob")]);
    const { result } = renderHook(() => useReview());

    await act(async () => {
      expect(
        await result.current.loadAccount({ site: "lichess", username: "bob" }),
      ).toBe(true);
    });

    expect(result.current.username).toBe("bob");
    expect(result.current.games.map((entry) => entry.id)).toEqual(["bob-1"]);
    expect(window.location.search).toBe("?site=lichess&user=bob");
  });

  it("ignores an old refresh after switching players, including in storage", async () => {
    seedSession({ fetchedAt: 0 });
    const refresh = deferred<ParsedGame[]>();
    const replacement = [game("new", "carol")];
    mockFetch.mockReturnValueOnce(refresh.promise).mockResolvedValueOnce(replacement);
    const { result } = renderHook(() => useReview());

    await act(() => result.current.loadAccount({ site: "lichess", username: "carol" }));
    await act(async () => refresh.resolve(games(5)));

    expect(result.current.username).toBe("carol");
    expect(result.current.games).toEqual(replacement);
    expect(loadSession(window.localStorage)).toMatchObject({
      username: "carol",
      games: replacement,
    });
  });

  it("keeps an open review on screen when the game list refreshes", async () => {
    seedSession({ fetchedAt: 0 });
    const refresh = deferred<ParsedGame[]>();
    mockFetch.mockReturnValueOnce(refresh.promise);
    const { result } = renderHook(() => useReview());

    await act(() => result.current.review(result.current.games[0]));
    await act(async () => refresh.resolve(games(5)));

    expect(result.current.games).toHaveLength(5);
    expect(result.current.current?.id).toBe("g0");
    expect(result.current.phase).toBe("done");
  });
});

describe("review cancellation", () => {
  it("ignores an engine failure from a game the player has left", async () => {
    seedSession();
    const first = gameWithClocks();
    const search = deferred<never>();
    pool.analyse.mockReset().mockReturnValueOnce(search.promise);
    pool.dispose.mockClear();
    const { result } = renderHook(() => useReview());

    let run: Promise<void>;
    act(() => { run = result.current.review(first); });
    await waitFor(() => expect(pool.analyse).toHaveBeenCalledOnce());
    act(() => result.current.backToPicker());
    await act(() => result.current.review(game("second")));
    await act(async () => {
      search.reject(new EngineFailure("late failure"));
      await run;
    });

    expect(result.current.current?.id).toBe("second");
    expect(result.current.phase).toBe("done");
    expect(result.current.error).toBeNull();
    expect(pool.dispose).not.toHaveBeenCalled();
  });
});
