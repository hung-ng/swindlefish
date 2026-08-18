import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LABEL_COPY, type MoveLabel } from "../review/classification";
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
    secondsSpent: null,
    scoreBefore: null,
    scoreAfter: null,
    engineBefore: null,
    engineAfter: null,
    cost: null,
    classification: null,
    k: null,
    candidateCount: null,
    narrowness: ply % 2 === 1 ? "pending" : "inapplicable",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
    ...overrides,
  };
}

function classified(label: MoveLabel, pointsLost: number) {
  return {
    label,
    symbol: LABEL_COPY[label].symbol,
    pointsLost,
    achievement: label === "brilliant" || label === "great",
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
    expect(screen.queryByText(/cost|threw/i)).not.toBeInTheDocument();
  });

  it("shows only visible chess annotations in routine score cells", () => {
    render(
      <MoveTable
        frames={[
          frame(1, { classification: classified("good", 1) }),
          frame(2, { classification: classified("mistake", 14) }),
        ]}
        selectedPly={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.queryByText("Good")).not.toBeInTheDocument();
    expect(screen.queryByText("▲")).not.toBeInTheDocument();
    expect(screen.queryByText("▼")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Mistake, 14 practical points lost")).toHaveTextContent("?");
  });

  it("shows time spent when it is known, and nothing when it is not", () => {
    const { container } = render(
      <MoveTable
        frames={[
          frame(1, { secondsSpent: 12 }),
          frame(2, { secondsSpent: null }),
          frame(3, { secondsSpent: 95.4 }),
        ]}
        selectedPly={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getByText("12.0s")).toBeInTheDocument();
    expect(screen.getByText("1:35.4")).toBeInTheDocument();
    expect(
      container.querySelector(".move-cell-button > .move-spent"),
    ).not.toBeNull();
  });

  it("still lists an unanalysed move without fabricating a grade", () => {
    render(<MoveTable frames={[frame(1)]} selectedPly={null} onSelect={() => {}} />);
    expect(screen.getByRole("button", { name: /e4/ })).toBeInTheDocument();
    expect(screen.queryByText(/cost|threw/i)).not.toBeInTheDocument();
  });

  it("uses an accessible compact ellipsis while analysis is pending", () => {
    render(
      <MoveTable
        frames={[frame(1)]}
        selectedPly={null}
        onSelect={() => {}}
      />,
    );
    expect(screen.getByLabelText("Analysis pending")).toHaveTextContent("…");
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

  it("keeps the score visible but disables move selection while locked", async () => {
    const onSelect = vi.fn();
    render(
      <MoveTable
        frames={[frame(1), frame(2)]}
        selectedPly={null}
        onSelect={onSelect}
        locked
      />,
    );

    expect(screen.getByRole("button", { name: /e4/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: /e5/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: /e5/ }));
    expect(onSelect).not.toHaveBeenCalled();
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
