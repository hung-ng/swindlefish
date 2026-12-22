import { useEffect, useRef, useState } from "react";
import { fetchRecentGames as fetchChesscomGames } from "./chesscom/api";
import { fetchRecentGames as fetchLichessGames } from "./lichess/api";
import type { ParsedGame } from "./lichess/pgn";
import { playerSide } from "./playerSide";
import { parseReviewUrl, reviewSearch } from "./review/urlState";
import { isFresh, loadSession, saveSession, type AccountIdentity } from "./session";
import { useGameAnalysis } from "./useGameAnalysis";

export type { AccountIdentity, Site } from "./session";

export type Phase = "idle" | "fetching" | "picking" | "reviewing" | "done";
type FetchMode = "load" | "restore" | "background" | "more";

export const PAGE_SIZE = 10;
const DEFAULT_MAX = 30;
export const FETCH_MORE_STEP = 30;

function browserStorage(): Storage | undefined {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

function readRoute() {
  const route = parseReviewUrl(typeof window === "undefined" ? "" : window.location.search);
  const account: AccountIdentity = {
    site: route.site ?? "lichess",
    username: route.username ?? "",
  };
  return { account, page: route.username ? route.page - 1 : 0, gameId: route.gameId };
}

function sameAccount(left: AccountIdentity, right: AccountIdentity): boolean {
  return (
    left.site === right.site &&
    left.username.trim().toLowerCase() === right.username.trim().toLowerCase()
  );
}

function readStartup() {
  const route = readRoute();
  const stored = loadSession(browserStorage());
  const restored = stored && (!route.account.username || sameAccount(stored, route.account))
    ? stored
    : null;
  // Storage caps the list even when a previous fetch covered more pages.
  const needsFetch = route.account.username !== "" &&
    (!restored || restored.games.length <= route.page * PAGE_SIZE);
  return { ...route, restored, needsFetch };
}

function writeUrl(
  mode: "push" | "replace",
  account: AccountIdentity,
  page: number,
  gameId: string | null = null,
) {
  if (typeof window === "undefined") return;
  const search = reviewSearch(window.location.search, { ...account, page: page + 1, gameId });
  const url = `${window.location.pathname}${search}${window.location.hash}`;
  const state = { ...window.history.state, swindlefish: gameId ? "review" : "picker" };
  if (mode === "push") window.history.pushState(state, "", url);
  else window.history.replaceState(state, "", url);
}

export function useReview() {
  const [startup] = useState(readStartup);
  const [session, setSession] = useState(startup.restored);
  const [page, setPageState] = useState(startup.page);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<FetchMode | null>(startup.needsFetch ? "restore" : null);
  const latestRequest = useRef(0);
  const startupGame = useRef(startup.gameId);
  const analysis = useGameAnalysis();

  const account = session ?? startup.account;
  const { site, username } = account;
  const games = session?.games ?? [];
  const pageCount = Math.max(1, Math.ceil(games.length / PAGE_SIZE));
  const { current, progress } = analysis;

  let phase: Phase;
  if (current) phase = progress ? "reviewing" : "done";
  else if (loading === "load" || loading === "restore") phase = "fetching";
  else phase = games.length ? "picking" : "idle";

  async function fetchGames(
    target: AccountIdentity,
    max: number,
    mode: FetchMode,
  ): Promise<boolean> {
    const request = ++latestRequest.current;
    const site = target.site;
    const username = target.username.trim();
    setError(null);
    setLoading(mode);
    try {
      // Start the WASM workers while the game list is in flight.
      analysis.warm();
      const fetch = site === "lichess" ? fetchLichessGames : fetchChesscomGames;
      const games = await fetch(username, max);
      if (request !== latestRequest.current) return false;
      if (games.length === 0) {
        setError(`No games with clocks found for "${username}". Check the spelling or try the other site.`);
        return false;
      }

      const next = { site, username, games, max, fetchedAt: Date.now() };
      setSession(next);
      saveSession(browserStorage(), next);
      if (mode === "load") {
        startupGame.current = null;
        analysis.stop();
        setPageState(0);
        writeUrl("push", next, 0);
      }
      return true;
    } catch (cause) {
      if (request === latestRequest.current) {
        setError(cause instanceof Error ? cause.message : String(cause));
      }
      return false;
    } finally {
      if (request === latestRequest.current) setLoading(null);
    }
  }

  function loadAccount(target: AccountIdentity) {
    return fetchGames(target, DEFAULT_MAX, "load");
  }

  async function fetchMore() {
    await fetchGames(account, (session?.max ?? DEFAULT_MAX) + FETCH_MORE_STEP, "more");
  }

  function setPage(next: number) {
    setPageState(next);
    writeUrl("push", account, next);
  }

  function backToPicker() {
    analysis.stop();
    setError(null);
    // A shared game URL may be the tab's first entry.
    writeUrl("replace", account, page);
  }

  async function review(game: ParsedGame, syncUrl = true) {
    const side = playerSide(game, username);
    if (side === null) {
      setError(`"${username}" did not play in that game.`);
      return;
    }

    setError(null);
    if (syncUrl) writeUrl("push", account, page, game.id);
    try {
      await analysis.start(game, side, site);
    } catch (cause) {
      writeUrl("replace", account, page);
      setError(cause instanceof Error ? cause.message : String(cause));
    }
  }

  function openLinkedGame(gameId: string) {
    const game = games.find((entry) => entry.id === gameId);
    if (game) void review(game, false);
    else setError(`Game "${gameId}" was not found in ${username}'s fetched games.`);
  }

  // Restore the shared page or refresh the cached list once, even in Strict Mode.
  useEffect(() => {
    if (latestRequest.current !== 0) return;
    if (startup.needsFetch) {
      const required = Math.max(DEFAULT_MAX, (startup.page + 1) * PAGE_SIZE);
      void fetchGames(account, required, "restore");
    } else if (session && !isFresh(session, Date.now())) {
      void fetchGames(account, session.max, games.length ? "background" : "restore");
    }
  }, []);

  useEffect(() => {
    if (!startupGame.current || phase !== "picking") return;
    if (startup.needsFetch && session === startup.restored) return;
    const gameId = startupGame.current;
    startupGame.current = null;
    openLinkedGame(gameId);
  }, [session, phase]);

  // Wait for the requested page before clamping it to the cached list.
  useEffect(() => {
    if (!games.length || loading === "restore" || page < pageCount) return;
    setPageState(pageCount - 1);
    writeUrl("replace", account, pageCount - 1, current?.id);
  }, [games.length, loading, page, pageCount, current?.id]);

  useEffect(() => {
    const onPopState = () => {
      const route = readRoute();
      if (!route.account.username || !sameAccount(account, route.account)) {
        // Cross-account history uses the same restore path as a shared link.
        window.location.reload();
        return;
      }

      setPageState(Math.min(route.page, pageCount - 1));
      if (!route.gameId) {
        analysis.stop();
        setError(null);
      } else if (current?.id !== route.gameId) {
        openLinkedGame(route.gameId);
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [current, session, pageCount]);

  return {
    username,
    site,
    phase,
    error,
    games,
    reviewed: analysis.reviewed,
    current,
    progress,
    isComplete: analysis.isComplete,
    orientation: analysis.orientation,
    analyser: analysis.analyser,
    loadAccount,
    clearError: () => setError(null),
    review,
    page,
    setPage,
    pageCount,
    pageGames: games.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE),
    fetchMore,
    isFetchingMore: loading === "more",
    lastFetchedAt: session?.fetchedAt ?? null,
    backToPicker,
  };
}
