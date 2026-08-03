import { parsePgn, type ParsedGame } from "./pgn";

const EXPORT_BASE = "https://lichess.org/api/games/user";

/**
 * Split a newline-delimited PGN stream into individual games.
 *
 * Games are separated by a blank line before the next `[Event ` header. Splitting
 * on a bare blank line would also cut every game in half, since PGN requires a
 * blank line between a game's headers and its movetext.
 */
export function splitGames(text: string): string[] {
  return text
    .replace(/\r\n/g, "\n")
    .split(/\n\s*\n(?=\[Event )/)
    .map((chunk) => chunk.trim())
    .filter((chunk) => chunk.length > 0);
}

/**
 * Recent games for a user, newest first.
 *
 * The export endpoint streams newline-delimited PGN and is CORS-open, which is
 * what lets this app stay backendless. `clocks=true` is not optional: without the
 * %clk tags the practical curve has nothing to say that the engine bar does not.
 * `evals=true` seeds the bar instantly while the WASM engine catches up.
 */
export async function fetchRecentGames(username: string, max = 10): Promise<ParsedGame[]> {
  const params = new URLSearchParams({
    max: String(max),
    clocks: "true",
    evals: "true",
    opening: "false",
  });
  const response = await fetch(`${EXPORT_BASE}/${encodeURIComponent(username)}?${params}`, {
    headers: { Accept: "application/x-chess-pgn" },
  });

  if (response.status === 404) {
    throw new Error(`No Lichess account found for "${username}".`);
  }
  if (response.status === 429) {
    throw new Error("Lichess is rate-limiting this client. Wait a minute and retry.");
  }
  if (!response.ok) {
    throw new Error(`Lichess export failed (HTTP ${response.status}).`);
  }

  return splitGames(await response.text()).map(parsePgn);
}
