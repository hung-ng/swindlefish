import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { MoveFrame } from "../review/timeline";
import { MoveTable } from "./MoveTable";

function frame(ply: number, overrides: Partial<MoveFrame> = {}): MoveFrame {
  return {
    ply,
    san: ply % 2 === 1 ? "e4" : "e5",
    uci: "e2e4",
    moverIsWhite: ply % 2 === 1,
    isReviewedPlayer: ply % 2 === 1,
    fenBefore: "",
    fenAfter: "",
    whiteClockBefore: null,
    blackClockBefore: null,
    whiteClockAfter: null,
    blackClockAfter: null,
    scoreBefore: null,
    scoreAfter: null,
    engineBefore: null,
    engineAfter: null,
    cost: null,
    label: null,
    k: null,
    candidateCount: null,
    narrowness: ply % 2 === 1 ? "pending" : "inapplicable",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
    ...overrides,
  };
}

describe("MoveTable", () => {
  it("renders every ply as a two-column score, graded or not", () => {
    // Plan 018 §5.1: a conventional SAN score. All rows exist as soon as the PGN
    // parses (018 §7), so an ungraded move is still listed.
    render(
      <MoveTable
        frames={[frame(1), frame(2), frame(3)]}
        selectedPly={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getAllByRole("row")).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /e4|e5/ })).toHaveLength(3);
  });

  it("never fabricates a grade for an unanalysed move", () => {
    render(<MoveTable frames={[frame(1)]} selectedPly={null} onSelect={() => {}} />);
    expect(screen.queryByText("cheap")).not.toBeInTheDocument();
    expect(screen.getByText(/analysing/i)).toBeInTheDocument();
  });

  it("shows cost and label once a move is graded", () => {
    render(
      <MoveTable
        frames={[frame(1, { label: "costly", cost: 0.14 })]}
        selectedPly={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getByText("costly")).toBeInTheDocument();
    expect(screen.getByText("−14")).toBeInTheDocument();
  });

  it("shows narrowness only on reviewed-player moves", () => {
    render(
      <MoveTable
        frames={[
          frame(1, {
            label: "costly",
            cost: 0.2,
            k: 2,
            candidateCount: 20,
            narrowness: "known",
            wasNarrowWin: true,
          }),
          frame(2, {
            label: "costly",
            cost: 0.2,
            narrowness: "inapplicable",
            wasNarrowWin: true,
          }),
        ]}
        selectedPly={null}
        onSelect={() => {}}
      />,
    );
    const narrow = screen.getAllByText(/narrow/i);
    expect(narrow).toHaveLength(1);
  });

  it("does not badge a quiet position as narrow", () => {
    // Regression, caught in the browser: `countWinPreserving` returns 0 in any
    // position where nothing is winning, so gating the badge on `k <= 3` alone
    // labelled every ordinary opening move "narrow 0/20". Narrowness requires a
    // *winning* position, which is what `wasNarrowWin` carries.
    render(
      <MoveTable
        frames={[
          frame(1, {
            label: "cheap",
            cost: 0,
            k: 0,
            candidateCount: 20,
            narrowness: "known",
            wasNarrowWin: false,
          }),
        ]}
        selectedPly={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.queryByText(/narrow/i)).not.toBeInTheDocument();
  });

  it("marks the selected move with state, not colour alone", () => {
    // Plan 018 §10: selection must be communicated with text and state.
    render(<MoveTable frames={[frame(1), frame(2)]} selectedPly={2} onSelect={() => {}} />);
    const selected = screen.getByRole("button", { name: /e5/ });
    expect(selected).toHaveAttribute("aria-current", "true");
  });

  it("reports the selected ply when a move is clicked", async () => {
    const onSelect = vi.fn();
    render(
      <MoveTable frames={[frame(1), frame(2)]} selectedPly={null} onSelect={onSelect} />,
    );
    await userEvent.click(screen.getByRole("button", { name: /e5/ }));
    expect(onSelect).toHaveBeenCalledWith(2);
  });

  it("distinguishes reviewed-player rows from the opponent's", () => {
    // Plan 018 §5.1: the score must still read as one player's review rather than
    // a symmetric report card.
    render(
      <MoveTable frames={[frame(1), frame(2)]} selectedPly={null} onSelect={() => {}} />,
    );
    expect(screen.getByRole("button", { name: /e4/ })).toHaveClass("is-reviewed");
    expect(screen.getByRole("button", { name: /e5/ })).not.toHaveClass("is-reviewed");
  });
});
