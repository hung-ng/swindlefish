import type { ParsedGame } from "./lichess/pgn";

/**
 * Repeated from `useReview` rather than imported.
 *
 * Importing it would make `session` and `useReview` mutually dependent, and this
 * module deliberately sits below the hook so its tests need nothing from React.
 * The structural check below is the single place the two must agree.
 */
type Site = "lichess" | "chesscom";

/** Where the session blob lives. One key, one origin, one account at a time. */
export const SESSION_KEY = "swindlefish-review-session";
const GAME_SCHEMA = 2;

/**
 * How long a fetched game list is trusted without going back to the network.
 *
 * The window is what keeps reload-spam free: refreshing repeatedly inside it
 * costs zero requests, which matters because chess.com's fetch walks whole
 * monthly archives that "can be several megabytes" (`chesscom/api.ts`).
 */
export const FRESH_FOR_MS = 10 * 60 * 1000;

/**
 * Cap on games written to storage. The in-memory list may grow past this via
 * "fetch more"; only the cache is bounded, so a long session cannot exhaust the
 * origin's quota.
 */
export const MAX_STORED_GAMES = 30;

/**
 * The slice of `localStorage` this module needs.
 *
 * Injected rather than read off `window` so these functions run in Vitest's
 * node project, where no global `localStorage` exists.
 */
export interface SessionStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

export interface StoredSession {
  site: Site;
  username: string;
  games: ParsedGame[];
  /** `Date.now()` when `games` came back from the network. */
  fetchedAt: number;
  /** The `max` that produced `games`; what "fetch more" increments. */
  max: number;
}

/** Whether a stored list is young enough to show without refetching. */
export function isFresh(session: StoredSession, now: number): boolean {
  return now - session.fetchedAt < FRESH_FOR_MS;
}

/**
 * Structural check on parsed JSON.
 *
 * The value may predate a schema change or belong to another app on the same
 * origin, so nothing about its shape can be assumed.
 */
function isStoredSession(value: unknown): value is StoredSession {
  if (typeof value !== "object" || value === null) return false;
  const candidate = value as Record<string, unknown>;
  return (
    (candidate.site === "lichess" || candidate.site === "chesscom") &&
    typeof candidate.username === "string" &&
    Array.isArray(candidate.games) &&
    typeof candidate.fetchedAt === "number" &&
    typeof candidate.max === "number"
  );
}

/** Repair the one parser invariant older cached chess.com games can violate. */
function restoreBareIncrement(game: ParsedGame): ParsedGame {
  if (game === null || typeof game !== "object") return game;
  if (game.increment !== null && game.increment !== undefined) return game;
  if (typeof game.timeControl !== "string" || game.timeControl.includes("+")) {
    return game;
  }

  const base = Number(game.timeControl);
  return Number.isFinite(base) && base > 0 ? { ...game, increment: 0 } : game;
}

/**
 * Read the stored session, or `null` if there isn't a usable one.
 *
 * Total by construction: a corrupt or unreachable cache degrades to the same
 * experience as a first visit rather than breaking the app.
 */
export function loadSession(storage: SessionStorage | undefined): StoredSession | null {
  if (!storage) return null;
  try {
    const raw = storage.getItem(SESSION_KEY);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isStoredSession(parsed)) return null;
    // Older lists lack clock coverage and use post-game ratings. Keep the
    // account so a deep link can reopen the game after a fresh archive fetch.
    const { site, username, max, games, fetchedAt } = parsed;
    if (!("schema" in parsed) || parsed.schema !== GAME_SCHEMA) {
      return { site, username, max, games: [], fetchedAt: 0 };
    }
    return { site, username, max, games: games.map(restoreBareIncrement), fetchedAt };
  } catch {
    return null;
  }
}

/** Write the session, silently doing nothing if storage refuses. */
export function saveSession(
  storage: SessionStorage | undefined,
  session: StoredSession,
): void {
  if (!storage) return;
  try {
    const bounded: StoredSession = {
      ...session,
      games: session.games.slice(0, MAX_STORED_GAMES),
    };
    storage.setItem(SESSION_KEY, JSON.stringify({ ...bounded, schema: GAME_SCHEMA }));
  } catch {
    // Quota exhausted or storage disabled. The in-memory session continues;
    // only persistence across visits is lost, which is not worth an error.
  }
}
