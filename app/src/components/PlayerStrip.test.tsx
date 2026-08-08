import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PlayerStrip } from "./PlayerStrip";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

describe("PlayerStrip", () => {
  it("shows the rating when the source published one", () => {
    render(<PlayerStrip name="Alice" rating={1832} clock={91} isWhite fen={START} />);
    expect(screen.getByText("1832")).toBeInTheDocument();
  });

  it("says Unknown rather than inventing a rating", () => {
    // Plan 018 §4.2: the interface must not expose fabricated fallback ratings.
    // The model still uses 1500 internally via toModelInput; the view must not.
    render(<PlayerStrip name="Alice" rating={null} clock={null} isWhite fen={START} />);
    expect(screen.getAllByText("Unknown").length).toBeGreaterThan(0);
    expect(screen.queryByText("1500")).not.toBeInTheDocument();
  });

  it("formats the clock as minutes and seconds", () => {
    render(<PlayerStrip name="Alice" rating={1832} clock={91} isWhite fen={START} />);
    expect(screen.getByText("1:31")).toBeInTheDocument();
  });

  it("shows a result without claiming the player is the viewer", () => {
    render(
      <PlayerStrip
        name="Alice"
        rating={1832}
        clock={91}
        isWhite
        fen={START}
        resultChip={{ label: "Won", kind: "win", method: "Resignation" }}
      />,
    );
    expect(screen.getByText("Won")).toBeInTheDocument();
    expect(screen.queryByText("you")).not.toBeInTheDocument();
  });

  it("states how the game ended, not only that it did", () => {
    const { container } = render(
      <PlayerStrip
        name="Alice"
        rating={1832}
        clock={91}
        isWhite
        fen={START}
        resultChip={{ label: "Lost", kind: "loss", method: "Checkmate" }}
      />,
    );
    expect(screen.getByText("Checkmate", { exact: false })).toBeInTheDocument();
    // Won and Lost previously rendered identically; the kind is what colours it.
    expect(container.querySelector(".player-result.is-loss")).not.toBeNull();
  });

  it("carries captured material in the label, since the icons are decorative", () => {
    const missingBlackKnight =
      "r1bqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
    render(
      <PlayerStrip
        name="Alice"
        rating={1832}
        clock={91}
        isWhite
        fen={missingBlackKnight}
      />,
    );
    // The icons are aria-hidden, so a label naming only the group would leave a
    // screen reader with nothing after it.
    expect(screen.getByLabelText(/1 knight/)).toBeInTheDocument();
  });

  it("marks the captured set so the dark pieces can be outlined", () => {
    const missingBlackKnight =
      "r1bqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
    const { container } = render(
      <PlayerStrip
        name="Alice"
        rating={1832}
        clock={91}
        isWhite
        fen={missingBlackKnight}
      />,
    );
    // Black on the dark olive canvas is ~1.4:1 without this hook.
    expect(container.querySelector(".captured-icon.is-black")).not.toBeNull();
  });

  it("uses the board piece artwork for captured material", () => {
    const consoleError = vi.spyOn(console, "error").mockImplementation(() => {});
    const missingBlackKnight =
      "r1bqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
    const { container } = render(
      <PlayerStrip
        name="Alice"
        rating={1832}
        clock={91}
        isWhite
        fen={missingBlackKnight}
      />,
    );
    expect(container.querySelector(".captured-icon piece.knight.black")).not.toBeNull();
    expect(consoleError).not.toHaveBeenCalledWith(
      expect.stringContaining("unrecognized in this browser"),
      expect.anything(),
      expect.anything(),
    );
    consoleError.mockRestore();
  });
});
