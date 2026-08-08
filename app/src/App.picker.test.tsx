import { render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi, describe } from "vitest";
import { parsePgn, type ParsedGame } from "./lichess/pgn";
import { SESSION_KEY, type StoredSession } from "./session";

vi.mock("./lichess/api", () => ({ fetchRecentGames: vi.fn() }));
vi.mock("./chesscom/api", () => ({ fetchRecentGames: vi.fn() }));
vi.mock("./engine/stockfish", () => ({
  EnginePool: class {
    size = 1;
  },
  defaultPoolPlan: () => ({ workers: 1, threadsPerWorker: 1 }),
}));
vi.mock("./engine/idbCacheStore", () => ({ openCacheStore: () => Promise.resolve(null) }));
vi.mock("./components/ReviewWorkspace", () => ({
  ReviewWorkspace: () => <div />,
}));

import { App } from "./App";

/** A blitz game with clock tags, played by `alice` as White. */
const TIMED = `[Event "Rated blitz game"]
[Site "https://lichess.org/timed1"]
[White "alice"]
[Black "carlsen_fan"]
[WhiteElo "1800"]
[BlackElo "1842"]
[Result "0-1"]
[TimeControl "180+0"]
[UTCDate "2026.08.08"]
[UTCTime "10:00:00"]

1. e4 { [%clk 0:02:55] } 1... e5 { [%clk 0:02:50] } 2. Nf3 { [%clk 0:00:04] } 0-1`;

/** A daily game: no clock tags at all, so no trace can be drawn. */
const DAILY = `[Event "Daily game"]
[Site "https://chess.com/game/daily1"]
[White "slowpoke"]
[Black "alice"]
[WhiteElo "1600"]
[BlackElo "1700"]
[Result "0-1"]
[TimeControl "1/86400"]
[UTCDate "2026.08.07"]

1. e4 e5 2. Nf3 Nc6 0-1`;

function seed(games: ParsedGame[]): void {
  const session: StoredSession = {
    site: "lichess",
    username: "alice",
    games,
    fetchedAt: Date.now(),
    max: 30,
  };
  window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
}

beforeEach(() => {
  window.localStorage.clear();
  vi.useRealTimers();
});

describe("the game picker row", () => {
  it("names the opponent and marks which side the account played", () => {
    seed([parsePgn(TIMED), parsePgn(DAILY)]);
    render(<App />);

    // alice had White in the first game and Black in the second.
    const timed = screen.getByRole("button", { name: /vs carlsen_fan/ });
    const daily = screen.getByRole("button", { name: /vs slowpoke/ });
    expect(timed.querySelector(".game-side.is-white")).not.toBeNull();
    expect(daily.querySelector(".game-side.is-black")).not.toBeNull();
  });

  it("names the side in text, since the dot is decorative", () => {
    seed([parsePgn(TIMED), parsePgn(DAILY)]);
    render(<App />);

    // Adjacent inline spans concatenate with no separator in the accessible
    // name, so this asserts the words rather than a hopeful space between them.
    expect(screen.getByRole("button", { name: /As White,\s*vs carlsen_fan/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /As Black,\s*vs slowpoke/ })).toBeVisible();
  });

  it("spells out what the low reading means", () => {
    seed([parsePgn(TIMED)]);
    render(<App />);
    // "low 4s" on its own is too terse to be read out of context.
    expect(screen.getByLabelText("Lowest clock reached: 4s")).toBeInTheDocument();
  });

  it("shows the opponent's rating, not the account's own", () => {
    seed([parsePgn(TIMED)]);
    render(<App />);
    const row = screen.getByRole("button", { name: /vs carlsen_fan/ });
    expect(row.querySelector(".game-opponent-rating")).toHaveTextContent("1842");
    expect(row.querySelector(".game-opponent-rating")).not.toHaveTextContent("1800");
  });

  it("describes the clock without grading it", () => {
    seed([parsePgn(TIMED)]);
    render(<App />);

    const row = screen.getByRole("button", { name: /vs carlsen_fan/ });
    // The reading is the account's own lowest, stated plainly.
    expect(row.querySelector(".game-clock-low")).toHaveTextContent("low 4s");
    expect(row.querySelector(".clock-spark")).not.toBeNull();
    // Nothing on the row may imply a verdict the curve has not earned.
    expect(row).not.toHaveTextContent(/time trouble|blunder|worst|review this/i);
  });

  it("leaves the trace blank rather than inventing one", () => {
    // A daily game has no %clk tags; an absence is honest, a zero would not be.
    seed([parsePgn(DAILY)]);
    render(<App />);

    const row = screen.getByRole("button", { name: /vs slowpoke/ });
    expect(row.querySelector(".clock-spark")).toBeNull();
    expect(row.querySelector(".game-clock-low")).toBeNull();
    expect(row).not.toHaveTextContent(/low 0/);
  });

  it("places the game in time", () => {
    seed([parsePgn(TIMED)]);
    render(<App />);
    const row = screen.getByRole("button", { name: /vs carlsen_fan/ });
    expect(row.querySelector(".game-played")?.textContent).toBeTruthy();
  });

  it("renders a game cached before dates were parsed", () => {
    // `playedAt` is absent on anything stored by an older build. The row must
    // degrade to a blank date rather than crash or print "Invalid Date".
    const { playedAt: _dropped, ...stale } = parsePgn(TIMED);
    seed([stale as ParsedGame]);
    render(<App />);

    const row = screen.getByRole("button", { name: /vs carlsen_fan/ });
    expect(row.querySelector(".game-played")).toBeEmptyDOMElement();
    expect(row).not.toHaveTextContent(/Invalid Date|NaN/);
  });
});
