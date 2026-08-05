import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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
});
