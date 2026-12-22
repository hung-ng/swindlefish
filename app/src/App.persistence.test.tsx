import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import { fetchRecentGames as fetchChesscom } from "./chesscom/api";
import type { ParsedGame } from "./lichess/pgn";
import { saveSession, type StoredSession } from "./session";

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
  ReviewWorkspace: ({
    onBack,
    onHome,
    homeHref,
  }: {
    onBack: () => void;
    onHome: () => void;
    homeHref: string;
  }) => (
    <>
      <button type="button" onClick={onBack}>
        Choose another game
      </button>
      <a
        href={homeHref}
        onClick={(event) => {
          event.preventDefault();
          onHome();
        }}
      >
        Swindlefish home
      </a>
    </>
  ),
}));

import { App } from "./App";

function game(id: string): ParsedGame {
  const draw = id === "g1";
  const timeoutDraw = id === "g2";
  return {
    id,
    white: "alice",
    black: `opponent-${id}`,
    whiteRating: 1500,
    blackRating: 1490,
    timeControl: draw || timeoutDraw ? "60+0" : "180+1",
    initialClock: draw || timeoutDraw ? 60 : 180,
    increment: draw || timeoutDraw ? 0 : 1,
    result: draw || timeoutDraw ? "1/2-1/2" : "1-0",
    ending: draw ? "draw" : timeoutDraw ? "timeout" : "resignation",
    playedAt: null,
    positions: [],
  };
}

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState(null, "", "/");
  const session: StoredSession = {
    site: "chesscom",
    username: "alice",
    games: Array.from({ length: 30 }, (_, index) => game(`g${index}`)),
    fetchedAt: Date.now(),
    max: 30,
  };
  saveSession(window.localStorage, session);
});

it("moves between cached games and the landing page without refetching", async () => {
  const user = userEvent.setup();
  render(<App />);

  expect(screen.getByRole("heading", { name: "Pick a game" })).toBeVisible();
  expect(screen.getByRole("button", { name: /vs opponent-g0/ })).toBeVisible();

  await user.click(screen.getByRole("link", { name: "How it works" }));
  expect(
    screen.getByRole("heading", {
      name: "You were losing. They had 18 seconds.",
    }),
  ).toBeVisible();
  expect(window.location.search).toContain("view=home");

  await user.click(screen.getByRole("link", { name: "Back to my games" }));
  expect(screen.getByRole("heading", { name: "Pick a game" })).toBeVisible();
  expect(screen.getByRole("button", { name: /vs opponent-g0/ })).toBeVisible();
  expect(window.location.search).not.toContain("view=home");
});

it("keeps the active player's full list while editing a different username", async () => {
  const user = userEvent.setup();
  const recent = Array.from({ length: 60 }, (_, index) => ({
    ...game(`carol-${index}`),
    white: "carol",
  }));
  vi.mocked(fetchChesscom)
    .mockResolvedValueOnce(recent.slice(0, 30))
    .mockResolvedValueOnce(recent);
  render(<App />);

  const changePlayer = () => user.click(screen.getByRole("button", { name: "Change player" }));
  await changePlayer();
  await user.clear(screen.getByLabelText("Username"));
  await user.type(screen.getByLabelText("Username"), "carol");
  await user.click(screen.getByRole("button", { name: "Find my games" }));
  for (let page = 1; page < 3; page++) {
    await user.click(screen.getByRole("button", { name: "Next" }));
  }
  await user.click(screen.getByRole("button", { name: "Load 30 more" }));
  await user.click(screen.getByRole("button", { name: "Next" }));

  await changePlayer();
  const draft = screen.getByLabelText("Username");
  await user.clear(draft);
  await user.type(draft, "alice");
  expect(screen.getByText("carol")).toBeVisible();
  expect(screen.getByRole("button", { name: /vs opponent-carol-30/ })).toBeVisible();
  await user.clear(draft);
  await user.type(draft, "carol");
  expect(screen.getByLabelText("Page 4 of 6")).toBeVisible();
  expect(screen.getByRole("button", { name: /vs opponent-carol-30/ })).toBeVisible();
});

it("restores the cached picker when browser history leaves the landing view", async () => {
  const user = userEvent.setup();
  render(<App />);

  await user.click(screen.getByRole("link", { name: "How it works" }));
  expect(window.location.search).toContain("view=home");

  act(() => {
    window.history.replaceState(null, "", "/?site=chesscom&user=alice");
    window.dispatchEvent(new PopStateEvent("popstate"));
  });

  expect(screen.getByRole("heading", { name: "Pick a game" })).toBeVisible();
  expect(screen.getByRole("button", { name: /vs opponent-g0/ })).toBeVisible();
});

it("leaves an active review for home without carrying the game into its URL", async () => {
  const user = userEvent.setup();
  render(<App />);

  await user.click(screen.getByRole("button", { name: /vs opponent-g0/ }));
  const home = screen.getByRole("link", { name: "Swindlefish home" });
  expect(home.getAttribute("href")).not.toContain("game=");

  await user.click(home);
  expect(
    screen.getByRole("heading", {
      name: "You were losing. They had 18 seconds.",
    }),
  ).toBeVisible();
  expect(window.location.search).toContain("view=home");
  expect(window.location.search).not.toContain("game=");
  expect(screen.getByRole("link", { name: "Back to my games" })).toBeVisible();
});

it("returns from a review to the same cached picker page", async () => {
  const user = userEvent.setup();
  render(<App />);

  expect(screen.getByLabelText("Page 1 of 3")).toBeInTheDocument();
  // Rows name the opponent, not the pairing: the account is `alice`, so working
  // out which side she had is the row's job rather than the reader's.
  expect(screen.getByRole("button", { name: /vs opponent-g0/ })).toBeVisible();
  const win = screen.getByRole("button", { name: /vs opponent-g0/ });
  const draw = screen.getByRole("button", { name: /vs opponent-g1/ });
  const timeoutDraw = screen.getByRole("button", { name: /vs opponent-g2/ });
  expect(win).toHaveTextContent("Won");
  expect(win).toHaveTextContent("Resignation");
  expect(win.querySelector(".game-method")?.textContent).toBe(" · Resignation");
  expect(win.querySelector(".game-time")).toHaveTextContent("3+1");
  expect(draw).toHaveTextContent("Draw");
  expect(draw.querySelector(".game-time")).toHaveTextContent("1+0");
  expect(timeoutDraw.querySelector(".game-method")?.textContent).toBe(
    " · Time / material",
  );
  for (const row of [win, draw]) {
    expect(row.querySelector(".game-players")).not.toBeNull();
    expect(row.querySelector(".game-outcome")).not.toBeNull();
    expect(row.querySelector(".game-time")).not.toBeNull();
  }
  // The redundant result token is gone: "0.5-0.5" beside "Draw" said nothing
  // the label had not, and is not standard notation either.
  expect(win.querySelector(".game-result")).toBeNull();
  expect(draw).not.toHaveTextContent("0.5-0.5");
  // A draw by agreement has no method to state, so the element is not rendered.
  expect(draw.querySelector(".game-method")).toBeNull();
  expect(screen.queryByText(/you won|you lost|by resignation|by checkmate|on time/i)).toBeNull();
  expect(screen.queryByText(/estimated|minute|second/i)).toBeNull();
  expect(screen.queryByText(/\d+ moves/i)).toBeNull();
  expect(screen.queryByRole("button", { name: /vs opponent-g10/ })).toBeNull();

  await user.click(screen.getByRole("button", { name: "Next" }));
  expect(screen.getByLabelText("Page 2 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /vs opponent-g10/ })).toBeVisible();

  await user.click(screen.getByRole("button", { name: /vs opponent-g10/ }));
  await user.click(screen.getByRole("button", { name: "Choose another game" }));

  expect(screen.getByLabelText("Page 2 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /vs opponent-g10/ })).toBeVisible();
});
