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
  return {
    id,
    white: "alice",
    black: `opponent-${id}`,
    whiteRating: 1500,
    blackRating: 1490,
    timeControl: "180+0",
    initialClock: 180,
    result: "1-0",
    ending: "resignation",
    positions: [],
  };
}

beforeEach(() => {
  window.localStorage.clear();
  const session: StoredSession = {
    site: "lichess",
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
  expect(screen.queryByRole("button", { name: /alice vs opponent-g10/ })).toBeNull();

  await user.click(screen.getByRole("button", { name: "Next" }));
  expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /alice vs opponent-g10/ })).toBeVisible();

  await user.click(screen.getByRole("button", { name: /alice vs opponent-g10/ }));
  await user.click(screen.getByRole("button", { name: "Choose another game" }));

  expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /alice vs opponent-g10/ })).toBeVisible();
});
