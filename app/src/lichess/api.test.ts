import { afterEach, describe, expect, it, vi } from "vitest";
import { fetchRecentGames, splitGames } from "./api";
import { parsePgn } from "./pgn";

function game(id: string, white: string): string {
  return `[Event "Rated blitz game"]
[Site "https://lichess.org/${id}"]
[White "${white}"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1500"]
[BlackElo "1500"]
[TimeControl "180+0"]

1. e4 { [%clk 0:03:00] } 1... e5 { [%clk 0:02:58] } 1-0`;
}

describe("splitGames", () => {
  it("returns nothing for an empty stream", () => {
    expect(splitGames("")).toEqual([]);
    expect(splitGames("\n\n  \n")).toEqual([]);
  });

  it("returns a single game unchanged", () => {
    expect(splitGames(game("aaa", "alice"))).toHaveLength(1);
  });

  it("splits two games on the blank line before the next Event header", () => {
    const stream = `${game("aaa", "alice")}\n\n${game("bbb", "carol")}`;
    const parts = splitGames(stream);
    expect(parts).toHaveLength(2);
    expect(parsePgn(parts[0]).id).toBe("aaa");
    expect(parsePgn(parts[1]).id).toBe("bbb");
  });

  it("does not cut a game at the blank line between its headers and moves", () => {
    // Every PGN has one, so a naive blank-line split halves each game.
    const parts = splitGames(game("aaa", "alice"));
    expect(parts).toHaveLength(1);
    expect(parsePgn(parts[0]).positions).toHaveLength(2);
  });

  it("handles CRLF streams", () => {
    const stream = `${game("aaa", "alice")}\n\n${game("bbb", "carol")}`.replace(/\n/g, "\r\n");
    expect(splitGames(stream)).toHaveLength(2);
  });

  it("tolerates a trailing newline at the end of the stream", () => {
    expect(splitGames(`${game("aaa", "alice")}\n\n${game("bbb", "carol")}\n\n`)).toHaveLength(2);
  });
});

describe("fetchRecentGames error reporting", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("reports an unreachable network without the browser's own wording", async () => {
    // WebKit rejects with "Load failed" and Chrome with "Failed to fetch";
    // neither tells the user what to do about it.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Load failed")),
    );
    await expect(fetchRecentGames("alice")).rejects.toThrow(/Could not reach Lichess/);
  });

  it("does not claim the account is missing when the export 404s but the account resolves", async () => {
    // The export endpoint answers 404 while the concurrency limiter is shedding
    // load, but `api/user` still answers 200 — the real case behind a "load
    // failed" report.
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.includes("/api/games/user")
          ? ({ status: 404, ok: false } as Response)
          : ({ status: 200, ok: true, json: async () => ({ id: "drnykterstein" }) } as Response),
      ),
    );
    await expect(fetchRecentGames("DrNykterstein")).rejects.toThrow(
      /could not be exported right now/,
    );
  });

  it("offers a fallback the user can act on when the export is unavailable", async () => {
    // Neither cause that reaches here — a per-IP rate limit or an export outage —
    // is distinguishable from the response, so the message must not blame the
    // user's own concurrent requests: they have none to stop.
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.includes("/api/games/user")
          ? ({ status: 404, ok: false } as Response)
          : ({ status: 200, ok: true, json: async () => ({ id: "alice" }) } as Response),
      ),
    );
    await expect(fetchRecentGames("alice")).rejects.toThrow(/chess\.com will still work/);
  });

  it("names a closed account rather than blaming a throttle", async () => {
    // `api/user` answers 200 for closed accounts, so `.ok` alone cannot tell a
    // closed account apart from a shed export — the body's `disabled` flag can.
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) =>
        url.includes("/api/games/user")
          ? ({ status: 404, ok: false } as Response)
          : ({
              status: 200,
              ok: true,
              json: async () => ({ id: "hikaru", disabled: true }),
            } as Response),
      ),
    );
    await expect(fetchRecentGames("hikaru")).rejects.toThrow(/closed/);
  });

  it("gives time-based advice on a rate limit, not 'stop your other requests'", async () => {
    // Limits are per-IP and this app never runs two Lichess requests at once, so
    // a user behind a shared network has no request of their own to stop.
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ status: 429, ok: false }) as Response),
    );
    await expect(fetchRecentGames("alice")).rejects.toThrow(
      /limiting requests.*Wait about a minute/s,
    );
  });

  it("still reports a genuinely unknown account as missing", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ status: 404, ok: false }) as Response),
    );
    await expect(fetchRecentGames("nobody")).rejects.toThrow(/No Lichess account found/);
  });

  it("does not fire the probe until the export has settled", async () => {
    // Lichess sheds requests by concurrency, so a probe overlapping the export
    // it is diagnosing would compete for the very budget that just ran out.
    let inFlight = 0;
    let maxInFlight = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        inFlight += 1;
        maxInFlight = Math.max(maxInFlight, inFlight);
        await new Promise((resolve) => setTimeout(resolve, 0));
        inFlight -= 1;
        return url.includes("/api/games/user")
          ? ({ status: 404, ok: false } as Response)
          : ({ status: 200, ok: true, json: async () => ({ id: "alice" }) } as Response);
      }),
    );
    await expect(fetchRecentGames("alice")).rejects.toThrow();
    expect(maxInFlight).toBe(1);
  });
});
