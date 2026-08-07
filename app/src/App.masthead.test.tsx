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
  it("names the product and states the premise", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: /swindlefish/i })).toBeInTheDocument();
    expect(
      screen.getByText(/re-graded for the players and clocks that were actually there/i),
    ).toBeInTheDocument();
  });

  it("does not explain the project's own engine constraints", async () => {
    // The chess.com search cost is the project's reasoning, not the user's task.
    render(<App />);
    await userEvent.selectOptions(screen.getByLabelText("Site"), "chesscom");
    expect(screen.queryByText(/does not publish evaluations/i)).not.toBeInTheDocument();
  });
});
