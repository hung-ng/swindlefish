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
  let response: Response;
  try {
    response = await fetch(`${EXPORT_BASE}/${encodeURIComponent(username)}?${params}`, {
      headers: { Accept: "application/x-chess-pgn" },
    });
  } catch {
    // A rejected fetch surfaces the browser's own wording — "Load failed" on
    // WebKit, "Failed to fetch" on Chrome — which says nothing about what to do.
    // No status is available here: the browser discards the response, and the
    // status with it, whenever the reply carries no `access-control-allow-origin`.
    // That makes a site-side outage indistinguishable from a local network
    // failure, so this names both rather than blaming the user's connection.
    throw new Error(
      "Could not reach Lichess. Their API may be down — check your connection, " +
        "then try again in a few minutes.",
    );
  }

  if (response.status === 404) {
    // A 404 here is genuinely ambiguous. The endpoint returns it for an unknown
    // account, but it also returns it when lila's per-IP concurrency limiter
    // sheds the request: the stream is dropped and nginx serves a bare HTML 404
    // in place of the export. Only `/api/games/export/_ids` reports that
    // condition honestly, as a 429 reading "Please only run 2 request(s) at a
    // time". So this must not assert either cause on its own.
    //
    // The probe below runs *after* the export has settled, never alongside it —
    // under a concurrency limit an overlapping request would compete for the
    // very budget that just ran out.
    let probe: { ok: boolean; disabled: boolean } | null = null;
    try {
      const result = await fetch(
        `https://lichess.org/api/user/${encodeURIComponent(username)}`,
      );
      // `api/user` answers 200 for closed accounts too, flagging them only in
      // the body, so `.ok` alone would report a closed account as a shed export.
      const body = result.ok
        ? ((await result.json()) as { disabled?: boolean })
        : null;
      probe = { ok: result.ok, disabled: body?.disabled === true };
    } catch {
      // Leave it as the ambiguous case below rather than failing on the probe.
    }

    if (probe?.ok && probe.disabled) {
      throw new Error(`The Lichess account "${username}" is closed, so its games are unavailable.`);
    }
    if (probe?.ok) {
      // Two causes reach here and this code cannot tell them apart: a rate limit
      // against this IP (shared office/school networks pool one budget), or an
      // outage of the export tier. So state the observable fact and give the
      // remedy that covers both, without asserting a cause.
      throw new Error(
        `"${username}" exists on Lichess, but their games could not be exported right now. ` +
          "Wait about a minute and retry — if it keeps failing, Lichess's export service " +
          "may be down, and chess.com will still work in the meantime.",
      );
    }
    throw new Error(`No Lichess account found for "${username}".`);
  }
  if (response.status === 429) {
    // The 429 body sometimes reads "Please only run 2 request(s) at a time",
    // which invites "stop your other requests" as the advice. That misleads the
    // user this actually reaches: limits are per-IP, and this app never runs two
    // Lichess requests at once, so a user behind a shared network has no other
    // request of their own to stop. The docs' own guidance is time-based —
    // "waiting one minute will be sufficient, but some limits may require
    // longer" — so that is what this says.
    throw new Error(
      "Lichess is rate-limiting requests from your network. Wait about a minute and " +
        "retry; if it persists, chess.com will still work in the meantime.",
    );
  }
  if (!response.ok) {
    throw new Error(`Lichess export failed (HTTP ${response.status}).`);
  }

  return splitGames(await response.text()).map(parsePgn);
}
