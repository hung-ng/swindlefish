import { parsePgn, type ParsedGame } from "../lichess/pgn";

const PUB_BASE = "https://api.chess.com/pub/player";

interface ArchivePlayer {
  username?: string;
  /** The player's rating after this game, as in the PGN's `WhiteElo`/`BlackElo`. */
  rating?: number;
}

/** One entry of the monthly archive response. */
export interface ArchiveGame {
  pgn?: string;
  rules?: string;
  time_class?: string;
  rated?: boolean;
  end_time?: number;
  white?: ArchivePlayer;
  black?: ArchivePlayer;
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
  let response: Response;
  try {
    response = await fetch(
      `${PUB_BASE}/${encodeURIComponent(username.trim().toLowerCase())}/games/archives`,
    );
  } catch {
    // A rejected fetch would otherwise surface the browser's own "Load failed" /
    // "Failed to fetch" wording. The request never completed, so this cannot see
    // a status: the browser discards the response — and with it the status —
    // whenever the reply carries no `access-control-allow-origin`. Blaming the
    // user's connection alone would therefore be wrong, since an outage at
    // api.chess.com that drops its CORS headers lands here identically.
    throw new Error(
      "Could not reach chess.com. Their public API may be down. Check your " +
        "connection, then try again in a few minutes.",
    );
  }

  if (response.status === 404) {
    throw new Error(`No chess.com account found for "${username}".`);
  }
  if (response.status === 429) {
    throw new Error(
      "chess.com is limiting requests from this browser. Wait a minute and retry.",
    );
  }
  if (!response.ok) {
    throw new Error(`chess.com archive list failed (HTTP ${response.status}).`);
  }

  const body = (await response.json()) as { archives?: string[] };
  return body.archives ?? [];
}

/** Standard-chess games with a PGN from one monthly archive URL, oldest first. */
async function fetchArchiveGames(url: string): Promise<ArchiveGame[]> {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`chess.com archive fetch failed (HTTP ${response.status}).`);
  }

  const body = (await response.json()) as { games?: ArchiveGame[] };
  return (body.games ?? [])
    // Variants share the endpoint; the curve was fitted on standard chess only.
    .filter((game) => (game.rules ?? "chess") === "chess")
    .filter((game) => Boolean(game.pgn));
}

/**
 * Both players' ratings *before* each game, for the archive owner's games.
 *
 * chess.com's `WhiteElo`/`BlackElo` are the ratings after the game, so they
 * carry its result: the winner's is already raised and the loser's lowered,
 * by up to 80 points at low ratings. The curves read ratings as Lichess writes
 * them, before the game, and a result hidden in the inputs would tilt every
 * position's score towards the actual outcome.
 *
 * The owner's pre-game rating is the one they left their previous rated game in
 * the same time class with. The opponent's is estimated as their post-game
 * rating moved back by the owner's change, which Glicko makes roughly equal and
 * opposite. With no earlier game in `games`, the ratings stay as published.
 *
 * `games` must be oldest first. Returns one entry per game, null where the
 * published ratings stand.
 */
export function pregameRatings(
  games: readonly ArchiveGame[],
  owner: string,
): Array<{ white: number; black: number } | null> {
  const name = owner.trim().toLowerCase();
  const lastByClass = new Map<string, number>();
  return games.map((game) => {
    const ownerIsWhite = game.white?.username?.toLowerCase() === name;
    const ownerIsBlack = game.black?.username?.toLowerCase() === name;
    const ownerPost = ownerIsWhite ? game.white?.rating : ownerIsBlack ? game.black?.rating : undefined;
    const oppPost = ownerIsWhite ? game.black?.rating : game.white?.rating;
    if (!game.rated || ownerPost === undefined || oppPost === undefined || !game.time_class) {
      return null;
    }
    const ownerPre = lastByClass.get(game.time_class);
    lastByClass.set(game.time_class, ownerPost);
    if (ownerPre === undefined) return null;
    const oppPre = oppPost + (ownerPost - ownerPre);
    return ownerIsWhite ? { white: ownerPre, black: oppPre } : { white: oppPre, black: ownerPre };
  });
}

/** Parse archive games (oldest first) with pre-game ratings where they can be found. */
export function parseArchiveGames(games: readonly ArchiveGame[], owner: string): ParsedGame[] {
  const pregame = pregameRatings(games, owner);
  return games.map((game, i) => {
    const parsed = parsePgn(game.pgn!);
    const ratings = pregame[i];
    return ratings === null
      ? { ...parsed, archiveRatings: "published" }
      : { ...parsed, archiveRatings: "estimated", whiteRating: ratings.white, blackRating: ratings.black };
  });
}

/**
 * Recent games for a chess.com player, newest first.
 *
 * Walks backwards from the newest archive until `max` games are collected, so a
 * player who has not moved this month still gets a list. Capped at a few months
 * because a single archive can be several megabytes. The archives fetched are
 * chained oldest first, so a month's first game takes its pre-game rating from
 * the month before when that month was fetched too.
 */
export async function fetchRecentGames(username: string, max = 10): Promise<ParsedGame[]> {
  const archives = await fetchArchives(username);
  if (archives.length === 0) return [];

  const fetched: ArchiveGame[][] = [];
  const MAX_ARCHIVES = 3;
  let count = 0;

  for (const url of archives.slice(-MAX_ARCHIVES).reverse()) {
    const games = await fetchArchiveGames(url);
    fetched.unshift(games);
    count += games.length;
    if (count >= max) break;
  }

  return parseArchiveGames(fetched.flat(), username).reverse().slice(0, max);
}
