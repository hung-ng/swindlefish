import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { parsePgn } from "../lichess/pgn";
import { ReviewWorkspace } from "./ReviewWorkspace";

const PGN = `[Event "Rated blitz game"]
[Site "https://lichess.org/ws123456"]
[White "Alice"]
[Black "bob"]
[Result "1-0"]
[WhiteElo "1800"]
[BlackElo "1700"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:55] } 1... e5 { [%clk 0:02:50] } 2. Nf3 { [%clk 0:02:45] } 1-0`;

function renderWorkspace(overrides = {}) {
  const game = parsePgn(PGN);
  return render(
    <ReviewWorkspace
      game={game}
      reviewed={null}
      report={null}
      orientation="white"
      isComplete={false}
      progress={{ done: 0, total: 3 }}
      site="lichess"
      onBack={() => {}}
      {...overrides}
    />,
  );
}

describe("ReviewWorkspace", () => {
  it("renders both player strips", () => {
    renderWorkspace();
    expect(screen.getByText("Alice")).toBeInTheDocument();
    expect(screen.getByText("bob")).toBeInTheDocument();
  });

  it("renders the complete score before any grade exists", () => {
    // Plan 018 §7: all SAN rows exist as soon as the PGN parses.
    renderWorkspace();
    expect(screen.getByRole("button", { name: /Nf3/ })).toBeInTheDocument();
  });

  it("shows the same state whether selected by row or by transport", async () => {
    // Plan 018 §11: selecting by move row, transport, timeline, shortcut, or
    // notable control must produce the same board state.
    renderWorkspace();
    await userEvent.click(screen.getByRole("button", { name: /^e4/ }));
    expect(screen.getByRole("button", { name: /^e4/ })).toHaveAttribute(
      "aria-current",
      "true",
    );

    await userEvent.click(screen.getByRole("button", { name: /^Start/ }));
    await userEvent.click(screen.getByRole("button", { name: /^Next move/ }));
    expect(screen.getByRole("button", { name: /^e4/ })).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("flips the board and the strips together", async () => {
    // Plan 018 §4.2: Flip Board reverses the board and player-strip order
    // together; the reviewed player is at the bottom by default.
    renderWorkspace();
    const stripNames = () =>
      screen
        .getAllByText(/^(Alice|bob)$/)
        .map((element) => element.textContent);
    expect(stripNames()[0]).toBe("bob");
    await userEvent.click(screen.getByRole("button", { name: /flip/i }));
    expect(stripNames()[0]).toBe("Alice");
  });
});
