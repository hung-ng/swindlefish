import { parsePgn, type ParsedGame } from "../lichess/pgn";

const PUB_BASE = "https://api.chess.com/pub/player";

/** One entry of the monthly archive response. */
interface ArchiveGame {
  pgn?: string;
  rules?: string;
  time_class?: string;
}

/**
 * chess.com games carry `%clk` on every ply but **never** `%eval`.
 *
 * That is the one structural difference from Lichess: there is nothing to seed
 * the review with, so every position needs a real engine search before it can be
 * graded. Callers should set `playerMovesFirst` on the lazy reviewer so the
 * player's own moves complete first.
 */
export const CHESSCOM_HAS_EVALS = false;

/**
 * Monthly archive URLs for a player, oldest first.
 *
 * chess.com paginates by month rather than offering "last N games", so finding
 * recent games means reading this index and then fetching the newest archive.
 */
export async function fetchArchives(username: string): Promise<string[]> {
  const response = await fetch(
    `${PUB_BASE}/${encodeURIComponent(username.trim().toLowerCase())}/games/archives`,
  );

  if (response.status === 404) {
    throw new Error(`No chess.com account found for "${username}".`);
  }
  if (response.status === 429) {
    throw new Error("chess.com is rate-limiting this client. Wait a minute and retry.");
  }
  if (!response.ok) {
    throw new Error(`chess.com archive list failed (HTTP ${response.status}).`);
  }

  const body = (await response.json()) as { archives?: string[] };
  return body.archives ?? [];
}

/** Standard-chess games from one monthly archive URL, newest first. */
export async function fetchArchive(url: string): Promise<ParsedGame[]> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`chess.com archive fetch failed (HTTP ${response.status}).`);
  }

  const body = (await response.json()) as { games?: ArchiveGame[] };
  const games = body.games ?? [];

  return games
    // Variants share the endpoint; the curve was fitted on standard chess only.
    .filter((game) => (game.rules ?? "chess") === "chess")
    .filter((game): game is ArchiveGame & { pgn: string } => Boolean(game.pgn))
    .map((game) => parsePgn(game.pgn))
    // Archives are oldest-first within a month.
    .reverse();
}

/**
 * Recent games for a chess.com player, newest first.
 *
 * Walks backwards from the newest archive until `max` games are collected, so a
 * player who has not moved this month still gets a list. Capped at a few months
 * because a single archive can be several megabytes.
 */
export async function fetchRecentGames(username: string, max = 10): Promise<ParsedGame[]> {
  const archives = await fetchArchives(username);
  if (archives.length === 0) return [];

  const collected: ParsedGame[] = [];
  const MAX_ARCHIVES = 3;

  for (const url of archives.slice(-MAX_ARCHIVES).reverse()) {
    collected.push(...(await fetchArchive(url)));
    if (collected.length >= max) break;
  }

  return collected.slice(0, max);
}
