import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./lichess/api", () => ({ fetchRecentGames: vi.fn() }));
vi.mock("./chesscom/api", () => ({ fetchRecentGames: vi.fn() }));
vi.mock("./engine/stockfish", () => ({
  EnginePool: class {
    size = 1;
  },
  defaultPoolPlan: () => ({ workers: 1, threadsPerWorker: 1 }),
}));
vi.mock("./engine/idbCacheStore", () => ({
  openCacheStore: () => Promise.resolve(null),
}));

import { App } from "./App";

beforeEach(() => {
  window.localStorage.clear();
});

describe("the entry screen", () => {
  it("opens on the Board & Clock landing page without a stored session", () => {
    render(<App />);
    expect(
      screen.getByRole("heading", {
        name: "You were losing. They had 18 seconds.",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText("Swindlefish")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Find my games" })).toBeEnabled();
    expect(screen.getByLabelText("Username")).toBeRequired();
  });

  it("does not explain the project's own engine constraints", async () => {
    // The chess.com search cost is the project's reasoning, not the user's task.
    render(<App />);
    await userEvent.click(screen.getByRole("button", { name: "Site" }));
    await userEvent.click(screen.getByRole("option", { name: "chess.com" }));
    expect(screen.queryByText(/does not publish evaluations/i)).not.toBeInTheDocument();
  });
});
