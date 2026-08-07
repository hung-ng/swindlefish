import { useEffect, useMemo, useRef, useState } from "react";
import { fetchRecentGames as fetchChesscomGames } from "./chesscom/api";
import { SwappableCacheStore } from "./engine/cacheStore";
import { openCacheStore } from "./engine/idbCacheStore";
import { EnginePool } from "./engine/stockfish";
import { fetchRecentGames as fetchLichessGames } from "./lichess/api";
import type { ParsedGame } from "./lichess/pgn";
import { playerSide } from "./playerSide";
import { isReviewComplete } from "./review/completion";
import { reviewGameLazily } from "./review/lazy";
import { accountReport } from "./review/report";
import type { ReviewedGame } from "./review/verdict";
import { isFresh, loadSession, saveSession, type StoredSession } from "./session";

export type Phase = "idle" | "fetching" | "picking" | "reviewing" | "done";

/**
 * Where games come from. Lichess includes evaluations in analysed PGNs;
 * chess.com includes none, so every position needs a local engine search.
 */
export type Site = "lichess" | "chesscom";

/** Games per picker page. Pure local slicing — turning pages never fetches. */
export const PAGE_SIZE = 10;

/** How many games a first fetch asks for. */
export const DEFAULT_MAX = 30;

/** How much "fetch more" widens the window each time. */
export const FETCH_MORE_STEP = 30;

/** Read browser storage without letting a blocked property access break render. */
function browserStorage(): Storage | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

export function useReview() {
  // Read once, at first render, so a restored session paints with the very
  // first frame — no empty-form flash and no effect to sequence.
  const [restored] = useState<StoredSession | null>(() => loadSession(browserStorage()));

  const [username, setUsernameState] = useState(restored?.username ?? "");
  const [site, setSiteState] = useState<Site>(restored?.site ?? "lichess");
  const [phase, setPhase] = useState<Phase>(restored ? "picking" : "idle");
  const [error, setError] = useState<string | null>(null);
  const [games, setGames] = useState<ParsedGame[]>(restored?.games ?? []);
  const [reviewed, setReviewed] = useState<ReviewedGame | null>(null);
  const [current, setCurrent] = useState<ParsedGame | null>(null);
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [page, setPage] = useState(0);
  const [max, setMax] = useState(restored?.max ?? DEFAULT_MAX);
  const [lastFetchedAt, setLastFetchedAt] = useState<number | null>(
    restored?.fetchedAt ?? null,
  );
  const [isFetchingMore, setIsFetchingMore] = useState(false);
  const engine = useRef<EnginePool | null>(null);
  /**
   * One store for the session, opened once and shared by every pool.
   *
   * Held in a ref rather than created per pool so that switching sites cannot
   * open a second connection to the same database and block on the version.
   */
  const store = useRef<SwappableCacheStore | null>(null);
  /** Identity of the review currently allowed to update state. */
  const activeRun = useRef<object | null>(null);
  /** Guards the one-shot background refresh of a stale restored list. */
  const refreshed = useRef(false);
  /**
   * The account `games` was fetched for, and the list itself.
   *
   * Kept in refs so that clearing the list on a username edit can be undone when
   * the original name is typed back, without making the restore depend on the
   * mount-time snapshot.
   */
  const fetchedFor = useRef<string | null>(restored?.username ?? null);
  const lastFetched = useRef<ParsedGame[]>(restored?.games ?? []);

  const report = useMemo(() => (reviewed ? accountReport([reviewed]) : null), [reviewed]);

  /** Record a successful fetch in memory, state, and browser storage. */
  function persist(nextGames: ParsedGame[], nextMax: number, at: number) {
    fetchedFor.current = username;
    lastFetched.current = nextGames;
    setLastFetchedAt(at);
    saveSession(browserStorage(), {
      site,
      username,
      games: nextGames,
      fetchedAt: at,
      max: nextMax,
    });
  }

  /**
   * Typing a different name invalidates the list on screen. The in-memory list
   * remains available if the account that owns it is typed back.
   */
  function setUsername(next: string) {
    setUsernameState(next);
    activeRun.current = null;
    setReviewed(null);
    setCurrent(null);
    setSelectedPly(null);
    setProgress(null);

    const owner = fetchedFor.current;
    const matches =
      owner !== null && next.trim().toLowerCase() === owner.trim().toLowerCase();
    if (matches) {
      setGames(lastFetched.current);
      setPhase(lastFetched.current.length > 0 ? "picking" : "idle");
      setPage(0);
      return;
    }
    setGames([]);
    setPhase("idle");
    setPage(0);
  }

  function setSite(next: Site) {
    setSiteState(next);
    activeRun.current = null;
    fetchedFor.current = null;
    lastFetched.current = [];
    setGames([]);
    setReviewed(null);
    setCurrent(null);
    setSelectedPly(null);
    setProgress(null);
    setPhase("idle");
    setPage(0);
  }

  async function fetchGames(requested: number, background: boolean) {
    setError(null);
    if (!background) setPhase("fetching");
    try {
      const fetch = site === "lichess" ? fetchLichessGames : fetchChesscomGames;
      // Spawn engines while the network call is in flight. Each costs about two
      // seconds of wasm startup, which would otherwise become visible latency.
      // The cache opens alongside rather than before, so neither waits.
      store.current ??= new SwappableCacheStore(openCacheStore());
      engine.current ??= new EnginePool({ store: store.current });
      const fetched = await fetch(username, requested);
      setGames(fetched);
      setMax(requested);
      setPage(0);
      persist(fetched, requested, Date.now());
      if (fetched.length === 0) {
        setError(`No games with clocks found for "${username}".`);
        setPhase("idle");
        return;
      }
      setPhase("picking");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
      setPhase(background && lastFetched.current.length > 0 ? "picking" : "idle");
    }
  }

  async function loadGames(requested: number = DEFAULT_MAX) {
    await fetchGames(requested, false);
  }

  /** Re-fetch a larger newest-first window without moving the visible page. */
  async function fetchMore() {
    const requested = max + FETCH_MORE_STEP;
    setIsFetchingMore(true);
    setError(null);
    try {
      const fetch = site === "lichess" ? fetchLichessGames : fetchChesscomGames;
      const fetched = await fetch(username, requested);
      setGames(fetched);
      setMax(requested);
      persist(fetched, requested, Date.now());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setIsFetchingMore(false);
    }
  }

  /** Leave the board while preserving the fetched list and its current page. */
  function backToPicker() {
    activeRun.current = null;
    setReviewed(null);
    setCurrent(null);
    setSelectedPly(null);
    setProgress(null);
    setError(null);
    setPhase("picking");
  }

  async function review(game: ParsedGame) {
    const side = playerSide(game, username);
    if (side === null) {
      setError(`"${username}" did not play in that game.`);
      return;
    }

    // Abandon an in-flight run before another review can update this view.
    const run = {};
    activeRun.current = run;

    setError(null);
    setCurrent(game);
    setReviewed(null);
    setSelectedPly(null);
    setPhase("reviewing");
    setProgress({ done: 0, total: game.positions.length });
    store.current ??= new SwappableCacheStore(openCacheStore());
    engine.current ??= new EnginePool({ store: store.current });

    try {
      await reviewGameLazily({
        game,
        playerIsWhite: side === "white",
        analyser: engine.current,
        // No chess.com positions are pre-seeded. Completing the player's move
        // pairs first makes grades appear at twice the rate.
        playerMovesFirst: site === "chesscom",
        concurrency: engine.current.size,
        onUpdate: (nextReview, done, total) => {
          if (activeRun.current !== run) return;
          setReviewed(nextReview);
          setProgress({ done, total });
          // Select the first grade, but never move the board after a user click.
          setSelectedPly((selected) => selected ?? nextReview.positions[0]?.ply ?? null);
        },
        shouldStop: () => activeRun.current !== run,
      });
      if (activeRun.current === run) setPhase("done");
    } catch (cause) {
      if (activeRun.current === run) {
        setError(cause instanceof Error ? cause.message : String(cause));
        setPhase("picking");
      }
    } finally {
      if (activeRun.current === run) setProgress(null);
    }
  }

  /** Refresh an expired restored list once without hiding it during the request. */
  useEffect(() => {
    if (refreshed.current) return;
    refreshed.current = true;
    if (!restored || restored.games.length === 0) return;
    if (isFresh(restored, Date.now())) return;
    void fetchGames(restored.max, true);
    // Mount-only by construction; `refreshed` makes re-entry a no-op.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const pageCount = Math.max(1, Math.ceil(games.length / PAGE_SIZE));
  const pageGames = games.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);

  const orientation = current ? (playerSide(current, username) ?? "white") : "white";

  /**
   * Whole-game figures are honest only once every reviewed-player move has a
   * grade. `orientation` derives from `username`, so any path that changes
   * source, account, or game must invalidate reviewed state the way `setSite`
   * does — otherwise this can read stale (018 §5.3).
   */
  const isComplete =
    current !== null && isReviewComplete(current, reviewed, orientation === "white");

  return {
    username,
    setUsername,
    site,
    setSite,
    phase,
    error,
    games,
    reviewed,
    current,
    selectedPly,
    setSelectedPly,
    progress,
    report,
    isComplete,
    orientation,
    loadGames,
    review,
    page,
    setPage,
    pageCount,
    pageGames,
    fetchMore,
    isFetchingMore,
    lastFetchedAt,
    backToPicker,
  };
}
