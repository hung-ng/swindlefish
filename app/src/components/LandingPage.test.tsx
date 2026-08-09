import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Chess } from "chess.js";
import { describe, expect, it, vi } from "vitest";
import { LANDING_POSITION_FEN, LandingPage } from "./LandingPage";

function renderLanding(overrides = {}) {
  const props = {
    site: "lichess" as const,
    username: "",
    busy: false,
    error: null,
    hasGames: false,
    gamesHref: "/?site=lichess&user=alice",
    onLoadAccount: vi.fn().mockResolvedValue(true),
    onBackToGames: vi.fn(),
    ...overrides,
  };
  return { ...render(<LandingPage {...props} />), props };
}

describe("LandingPage", () => {
  it("states the clock-aware premise in ordinary language", () => {
    const { container } = renderLanding();

    expect(
      screen.getByRole("heading", {
        name: "You were losing. They had 18 seconds.",
      }),
    ).toBeVisible();
    expect(
      screen.getByText(/your rating, your opponent, and both clocks in view/i),
    ).toBeVisible();
    expect(screen.getByLabelText("Opponent has 18 seconds remaining")).toBeVisible();
    expect(container).not.toHaveTextContent(/[—-]/);
  });

  it("shows a legal losing middlegame with real attacking chances", () => {
    const { container } = renderLanding();
    const chess = new Chess(LANDING_POSITION_FEN);
    const value = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 } as const;
    const material = chess.board().flat().reduce(
      (score, piece) =>
        score + (piece === null ? 0 : value[piece.type] * (piece.color === "b" ? 1 : -1)),
      0,
    );

    expect(chess.isGameOver()).toBe(false);
    expect(chess.inCheck()).toBe(false);
    expect(material).toBe(5);
    expect(chess.moves()).toEqual(
      expect.arrayContaining(["Nxe7+", "Nxh6+", "Qg5", "Qxh6"]),
    );
    expect(chess.moves()).toHaveLength(37);
    expect(
      Array.from(container.querySelectorAll("[data-square]"), (piece) =>
        piece.getAttribute("data-square"),
      ),
    ).toEqual([
      "a8",
      "c8",
      "d8",
      "f8",
      "g8",
      "a7",
      "b7",
      "c7",
      "e7",
      "f7",
      "d6",
      "e6",
      "g6",
      "h6",
      "f5",
      "c4",
      "e4",
      "h4",
      "d3",
      "g3",
      "a2",
      "b2",
      "c2",
      "f2",
      "h2",
      "f1",
      "g1",
    ]);
  });

  it("submits a labelled username and site form", async () => {
    const user = userEvent.setup();
    const { props } = renderLanding();

    await user.type(screen.getByLabelText("Username"), "alice");
    await user.click(screen.getByRole("button", { name: "Site" }));
    await user.click(screen.getByRole("option", { name: "chess.com" }));
    await user.click(screen.getByRole("button", { name: "Find my games" }));

    expect(props.onLoadAccount).toHaveBeenCalledWith({
      site: "chesscom",
      username: "alice",
    });
  });

  it("announces fetch errors without unmounting the form", () => {
    renderLanding({ error: "No games found. Check the spelling." });

    expect(screen.getByRole("status")).toHaveTextContent(
      "No games found. Check the spelling.",
    );
    expect(screen.getByLabelText("Username")).toBeVisible();
  });

  it("offers a return path only when cached games exist", async () => {
    const onBackToGames = vi.fn();
    const user = userEvent.setup();
    const { rerender } = renderLanding({ onBackToGames });

    expect(
      screen.queryByRole("link", { name: "Back to my games" }),
    ).toBeNull();

    rerender(
      <LandingPage
        site="lichess"
        username="alice"
        busy={false}
        error={null}
        hasGames
        gamesHref="/?site=lichess&user=alice"
        onLoadAccount={vi.fn().mockResolvedValue(true)}
        onBackToGames={onBackToGames}
      />,
    );
    await user.click(screen.getByRole("link", { name: "Back to my games" }));
    expect(onBackToGames).toHaveBeenCalledTimes(1);
  });
});
