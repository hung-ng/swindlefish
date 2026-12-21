import { useEffect, useMemo, useRef, useState } from "react";
import { fetchRecentGames as fetchChesscomGames } from "./chesscom/api";
import { SwappableCacheStore } from "./engine/cacheStore";
import { openCacheStore } from "./engine/idbCacheStore";
import { EnginePool } from "./engine/stockfish";
import type { Analyser } from "./review/pipeline";
import { fetchRecentGames as fetchLichessGames } from "./lichess/api";
import type { ParsedGame } from "./lichess/pgn";
import { playerSide } from "./playerSide";
import { isReviewComplete } from "./review/completion";
import { reviewGameLazily } from "./review/lazy";
import { accountReport } from "./review/report";
import { parseReviewUrl, reviewSearch } from "./review/urlState";
import type { ReviewedGame } from "./review/verdict";
import { isFresh, loadSession, saveSession } from "./session";

export type Phase = "idle" | "fetching" | "picking" | "reviewing" | "done";

/**
 * Where games come from. Lichess includes evaluations in analysed PGNs;
 * chess.com includes none, so every position needs a local engine search.
 */
export type Site = "lichess" | "chesscom";

export interface AccountIdentity {
  site: Site;
  username: string;
}

export interface AnalysisServices {
  analyse: Analyser["analyse"];
}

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

function browserSearch(): string {
  return typeof window === "undefined" ? "" : window.location.search;
}

function sameAccount(
  left: { site: Site; username: string },
  right: { site: Site; username: string },
): boolean {
  return (
    left.site === right.site &&
    left.username.trim().toLowerCase() === right.username.trim().toLowerCase()
  );
}

export function useReview() {
  // Read once, at first render, so a restored session paints with the very
  // first frame — no empty-form flash and no effect to sequence.
  const [startup] = useState(() => {
    const stored = loadSession(browserStorage());
    const route = parseReviewUrl(browserSearch());
    const routeAccount = route.username
      ? { site: route.site ?? "lichess", username: route.username }
      : null;
    const restored =
      stored &&
      (routeAccount === null ||
        sameAccount(stored, routeAccount))
        ? stored
        : null;
    return { route, restored };
  });
  const { restored } = startup;
  const startupFirstRequiredIndex = (startup.route.page - 1) * PAGE_SIZE;
  const startupNeedsFetch = Boolean(
    startup.route.username &&
      (!restored || restored.games.length <= startupFirstRequiredIndex),
  );

  const [username, setUsernameState] = useState(
    startup.route.username ?? restored?.username ?? "",
  );
  const [site, setSiteState] = useState<Site>(
    startup.route.site ?? restored?.site ?? "lichess",
  );
  const [phase, setPhase] = useState<Phase>(restored ? "picking" : "idle");
  const [error, setError] = useState<string | null>(null);
  const [games, setGames] = useState<ParsedGame[]>(restored?.games ?? []);
  const [reviewed, setReviewed] = useState<ReviewedGame | null>(null);
  const [current, setCurrent] = useState<ParsedGame | null>(null);
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const [page, setPageState] = useState(
    startup.route.username ? startup.route.page - 1 : 0,
  );
  const [max, setMax] = useState(restored?.max ?? DEFAULT_MAX);
  const [lastFetchedAt, setLastFetchedAt] = useState<number | null>(
    restored?.fetchedAt ?? null,
  );
  const [isFetchingMore, setIsFetchingMore] = useState(false);
  const [isRestoringRoute, setIsRestoringRoute] = useState(startupNeedsFetch);
  const engine = useRef<EnginePool | null>(null);
  /**
   * One store for the session, opened once and shared by every pool.
   *
   * Held in a ref rather than created per pool so that switching sites cannot
   * open a second connection to the same database and block on the version.
   */
  const store = useRef<SwappableCacheStore | null>(null);
  const analysisServices = useMemo<AnalysisServices>(() => {
    return {
      analyse: (fen, multipv, priority) => {
        store.current ??= new SwappableCacheStore(openCacheStore());
        engine.current ??= new EnginePool({ store: store.current });
        return engine.current.analyse(fen, multipv, priority);
      },
    };
  }, []);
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
  /** The startup deep link is consumed once games are available. */
  const startupGameHandled = useRef(false);

  const report = useMemo(() => (reviewed ? accountReport([reviewed]) : null), [reviewed]);

  function writeUrl(
    mode: "push" | "replace",
    next: { page?: number; gameId?: string | null } = {},
    marker: "picker" | "review" = "picker",
    account: AccountIdentity = { site, username },
  ) {
    if (typeof window === "undefined") return;
    const search = reviewSearch(window.location.search, {
      site: account.site,
      username: account.username,
      page: (next.page ?? page) + 1,
      gameId: next.gameId,
    });
    const url = `${window.location.pathname}${search}${window.location.hash}`;
    const state = { ...window.history.state, swindlefish: marker };
    if (mode === "push") window.history.pushState(state, "", url);
    else window.history.replaceState(state, "", url);
  }

  /** Record a successful fetch in memory, state, and browser storage. */
  function persist(
    nextGames: ParsedGame[],
    nextMax: number,
    at: number,
    account: AccountIdentity = { site, username },
  ) {
    fetchedFor.current = account.username;
    lastFetched.current = nextGames;
    setLastFetchedAt(at);
    saveSession(browserStorage(), {
      site: account.site,
      username: account.username,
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
      setPageState(0);
      return;
    }
    setGames([]);
    setPhase("idle");
    setPageState(0);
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
    setPageState(0);
  }

  async function fetchGames(
    requested: number,
    background: boolean,
    urlMode: "push" | "replace" | null = null,
    requestedAccount: AccountIdentity = { site, username },
    replaceAccount = false,
  ): Promise<boolean> {
    const account = {
      site: requestedAccount.site,
      username: requestedAccount.username.trim(),
    };
    setError(null);
    if (!background) setPhase("fetching");
    try {
      const fetch =
        account.site === "lichess" ? fetchLichessGames : fetchChesscomGames;
      // Spawn engines while the network call is in flight. Each costs about two
      // seconds of wasm startup, which would otherwise become visible latency.
      // The cache opens alongside rather than before, so neither waits.
      store.current ??= new SwappableCacheStore(openCacheStore());
      engine.current ??= new EnginePool({ store: store.current });
      const fetched = await fetch(account.username, requested);
      if (fetched.length === 0) {
        setError(
          `No games with clocks found for "${account.username}". Check the spelling or try the other site.`,
        );
        setPhase(games.length > 0 ? "picking" : "idle");
        return false;
      }

      if (replaceAccount) {
        activeRun.current = null;
        setReviewed(null);
        setCurrent(null);
        setSelectedPly(null);
        setProgress(null);
        setSiteState(account.site);
        setUsernameState(account.username);
      }
      setGames(fetched);
      setMax(requested);
      if (urlMode !== null) setPageState(0);
      persist(fetched, requested, Date.now(), account);
      setPhase("picking");
      if (urlMode) {
        writeUrl(urlMode, { page: 0, gameId: null }, "picker", account);
      }
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
      setPhase(background || games.length > 0 ? "picking" : "idle");
      return false;
    }
  }

  async function loadGames(requested: number = DEFAULT_MAX): Promise<boolean> {
    return fetchGames(requested, false, "push");
  }

  async function loadAccount(account: AccountIdentity): Promise<boolean> {
    return fetchGames(DEFAULT_MAX, false, "push", account, true);
  }

  function clearError() {
    setError(null);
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
  function leaveReview() {
    activeRun.current = null;
    setReviewed(null);
    setCurrent(null);
    setSelectedPly(null);
    setProgress(null);
    setError(null);
    setPhase("picking");
  }

  function backToPicker(syncUrl = true) {
    leaveReview();
    if (!syncUrl || typeof window === "undefined") return;
    // Replace rather than blindly going back: a shared game URL may be the
    // tab's first app entry, in which case Back would leave Swindlefish.
    writeUrl("replace", { gameId: null });
  }

  async function review(game: ParsedGame, syncUrl = true) {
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
    if (syncUrl) writeUrl("push", { gameId: game.id }, "review");
    try {
      store.current ??= new SwappableCacheStore(openCacheStore());
      engine.current ??= new EnginePool({ store: store.current });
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
        engine.current?.dispose();
        engine.current = null;
        backToPicker();
        setError(cause instanceof Error ? cause.message : String(cause));
      }
    } finally {
      if (activeRun.current === run) setProgress(null);
    }
  }

  function setPage(next: number) {
    setPageState(next);
    writeUrl("push", { page: next, gameId: null });
  }

  /** A shared account URL is useful without a matching localStorage session. */
  useEffect(() => {
    if (!startup.route.username) return;
    const required = Math.max(DEFAULT_MAX, startup.route.page * PAGE_SIZE);
    if (!startupNeedsFetch) return;
    // This also suppresses the stale-session refresh below: one foreground
    // request is enough, and it must be large enough to contain the shared page.
    refreshed.current = true;
    void fetchGames(required, false).finally(() => setIsRestoringRoute(false));
    // Startup-only by construction. The URL can change later through popstate,
    // whose listener below owns restoring that state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /** Open a game named by the startup URL once its account list is available. */
  useEffect(() => {
    const gameId = startup.route.gameId;
    if (
      gameId === null ||
      startupGameHandled.current ||
      games.length === 0 ||
      phase !== "picking"
    ) {
      return;
    }
    startupGameHandled.current = true;
    const game = games.find((entry) => entry.id === gameId);
    if (game) {
      void review(game, false);
    } else {
      setError(`Game "${gameId}" was not found in ${username}'s fetched games.`);
    }
    // The target itself is immutable startup state; later navigation is handled
    // by popstate rather than re-consuming this effect.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [games, phase]);

  /** Keep a stale or hand-edited page number inside the fetched list. */
  useEffect(() => {
    if (games.length === 0 || isRestoringRoute) return;
    const count = Math.max(1, Math.ceil(games.length / PAGE_SIZE));
    const bounded = Math.min(page, count - 1);
    if (bounded === page) return;
    setPageState(bounded);
    writeUrl(
      "replace",
      { page: bounded, gameId: current?.id ?? null },
      current ? "review" : "picker",
    );
    // Primitive list shape is sufficient; grades never alter picker pagination.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [games.length, isRestoringRoute, page]);

  /** Browser Back/Forward restores page and game without reloading this account. */
  useEffect(() => {
    const onPopState = () => {
      const route = parseReviewUrl(window.location.search);
      const routeAccount = route.username
        ? { site: route.site ?? "lichess", username: route.username }
        : null;
      if (routeAccount === null || !sameAccount({ site, username }, routeAccount)) {
        // Cross-account history is uncommon and materially changes every piece of
        // review state. A reload re-enters through the tested startup path and can
        // still paint instantly from the matching session cache.
        window.location.reload();
        return;
      }

      const count = Math.max(1, Math.ceil(games.length / PAGE_SIZE));
      setPageState(Math.min(route.page - 1, count - 1));
      if (route.gameId === null) {
        if (current !== null) leaveReview();
        return;
      }

      if (current?.id === route.gameId) return;
      const game = games.find((entry) => entry.id === route.gameId);
      if (game) void review(game, false);
      else {
        setError(
          `Game "${route.gameId}" was not found in ${username}'s fetched games.`,
        );
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
    // Rebind with current account/list/review state so the event handler never
    // restores against a stale render.
  }, [current, games, site, username]);

  /** Refresh an expired restored list once without hiding it during the request. */
  useEffect(() => {
    if (refreshed.current) return;
    refreshed.current = true;
    if (!restored || isFresh(restored, Date.now())) return;
    void fetchGames(restored.max, restored.games.length > 0);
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
    analysisServices,
    loadGames,
    loadAccount,
    clearError,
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
