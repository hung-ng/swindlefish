import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { parsePgn, type ParsedGame } from "../lichess/pgn";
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
  it("omits the trace when only the opponent has clock readings", () => {
    const game = parsePgn(`[White "alice"]
[Black "bob"]
[TimeControl "180+2"]

1. e4 e5 { [%clk 0:02:53] } 2. Nf3 *`);
    const { container } = renderPicker({ games: [game], pageGames: [game] });
    expect(container.querySelector(".clock-spark")).toBeNull();
    expect(screen.queryByText(/^low /)).toBeNull();
  });

  it("keeps confirmed readings in the picker and passes the original clocks to analysis", async () => {
    const game = parsePgn(`[White "alice"]
[Black "bob"]
[TimeControl "60+2"]

1. e4 e5 { [%clk 0:00:59] } 2. Nf3 { [%clk 0:01:02] } *`);
    const { props } = renderPicker({ games: [game], pageGames: [game] });
    expect(screen.getByText("1 recent game is ready.")).toBeVisible();
    expect(screen.getByLabelText("Lowest recorded clock time: 1:02")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: /vs bob/ }));
    expect(props.onReview).toHaveBeenCalledWith(game);
    expect(game.positions[0].whiteClockAfter).toBe(60);
  });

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
