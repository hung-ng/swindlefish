import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import type { ParsedGame } from "./lichess/pgn";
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
  ReviewWorkspace: ({ onBack }: { onBack: () => void }) => (
    <button type="button" onClick={onBack}>
      Choose another game
    </button>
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
    positions: [],
  };
}

beforeEach(() => {
  window.localStorage.clear();
  const session: StoredSession = {
    site: "chesscom",
    username: "alice",
    games: Array.from({ length: 30 }, (_, index) => game(`g${index}`)),
    fetchedAt: Date.now(),
    max: 30,
  };
  window.localStorage.setItem(SESSION_KEY, JSON.stringify(session));
});

it("returns from a review to the same cached picker page", async () => {
  const user = userEvent.setup();
  render(<App />);

  expect(screen.getByText("Page 1 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /alice vs opponent-g0/ })).toBeVisible();
  const win = screen.getByRole("button", { name: /alice vs opponent-g0/ });
  const draw = screen.getByRole("button", { name: /alice vs opponent-g1/ });
  const timeoutDraw = screen.getByRole("button", { name: /alice vs opponent-g2/ });
  expect(win).toHaveTextContent("Won");
  expect(win).toHaveTextContent("Resignation");
  expect(win.querySelector(".game-method")?.textContent).toBe("Resignation");
  expect(win.querySelector(".game-time")).toHaveTextContent("3+1");
  expect(win.querySelector(".game-result")).toHaveTextContent("1-0");
  expect(draw).toHaveTextContent("Draw");
  expect(draw.querySelector(".game-time")).toHaveTextContent("1+0");
  expect(draw.querySelector(".game-result")).toHaveTextContent("0.5-0.5");
  expect(timeoutDraw.querySelector(".game-method")?.textContent).toBe(
    "Time / material",
  );
  for (const row of [win, draw]) {
    expect(row.querySelector(".game-players")).not.toBeNull();
    expect(row.querySelector(".game-outcome")).not.toBeNull();
    expect(row.querySelector(".game-method")).not.toBeNull();
    expect(row.querySelector(".game-time")).not.toBeNull();
    expect(row.querySelector(".game-result")).not.toBeNull();
  }
  expect(draw.querySelector(".game-method")).toBeEmptyDOMElement();
  expect(screen.queryByText(/you won|you lost|by resignation|by checkmate|on time/i)).toBeNull();
  expect(screen.queryByText(/estimated|minute|second/i)).toBeNull();
  expect(screen.queryByText(/\d+ moves/i)).toBeNull();
  expect(screen.queryByRole("button", { name: /alice vs opponent-g10/ })).toBeNull();

  await user.click(screen.getByRole("button", { name: "Next" }));
  expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /alice vs opponent-g10/ })).toBeVisible();

  await user.click(screen.getByRole("button", { name: /alice vs opponent-g10/ }));
  await user.click(screen.getByRole("button", { name: "Choose another game" }));

  expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /alice vs opponent-g10/ })).toBeVisible();
});
