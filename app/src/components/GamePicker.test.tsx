import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ParsedGame } from "../lichess/pgn";
import { GamePicker } from "./GamePicker";

const GAME: ParsedGame = {
  id: "g1",
  white: "alice",
  black: "bob",
  whiteRating: 1500,
  blackRating: 1490,
  timeControl: "180+0",
  initialClock: 180,
  increment: 0,
  result: "1-0",
  ending: "resignation",
  playedAt: null,
  positions: [],
};

function renderPicker(overrides = {}) {
  const props = {
    site: "lichess" as const,
    username: "alice",
    phase: "picking" as const,
    error: null,
    games: [GAME],
    pageGames: [GAME],
    page: 0,
    pageCount: 1,
    fetchStep: 30,
    isFetchingMore: false,
    lastFetchedAt: Date.now(),
    homeHref: "/?site=lichess&user=alice&view=home",
    onLoadAccount: vi.fn().mockResolvedValue(true),
    onReview: vi.fn().mockResolvedValue(undefined),
    onSetPage: vi.fn(),
    onFetchMore: vi.fn().mockResolvedValue(undefined),
    onRefresh: vi.fn().mockResolvedValue(true),
    onShowLanding: vi.fn(),
    onClearError: vi.fn(),
    ...overrides,
  };
  return { ...render(<GamePicker {...props} />), props };
}

describe("GamePicker", () => {
  it("makes the landing page available from the returning screen", async () => {
    const user = userEvent.setup();
    const { props } = renderPicker();

    await user.click(screen.getByRole("link", { name: "How it works" }));
    expect(props.onShowLanding).toHaveBeenCalledTimes(1);
  });

  it("keeps the switcher and current games visible after a failed account load", async () => {
    const user = userEvent.setup();
    const onLoadAccount = vi.fn().mockResolvedValue(false);
    renderPicker({
      onLoadAccount,
      error: "No games with clocks found for \"carol\".",
    });

    await user.click(screen.getByRole("button", { name: "Change player" }));
    const username = screen.getByLabelText("Username");
    await user.clear(username);
    await user.type(username, "carol");
    await user.click(screen.getByRole("button", { name: "Find my games" }));

    expect(onLoadAccount).toHaveBeenCalledWith({
      site: "lichess",
      username: "carol",
    });
    expect(screen.getByLabelText("Username")).toBeVisible();
    expect(screen.getByRole("button", { name: /vs bob/i })).toBeVisible();
  });

  it("closes the switcher after a successful account load", async () => {
    const user = userEvent.setup();
    renderPicker();

    await user.click(screen.getByRole("button", { name: "Change player" }));
    await user.click(screen.getByRole("button", { name: "Find my games" }));

    expect(screen.queryByLabelText("Username")).toBeNull();
  });
});
