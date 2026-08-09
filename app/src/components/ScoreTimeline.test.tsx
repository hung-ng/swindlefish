import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import type { MoveFrame } from "../review/timeline";
import { ScoreTimeline } from "./ScoreTimeline";

function frame(ply: number): MoveFrame {
  return {
    ply,
    san: `m${ply}`,
    uci: "e2e4",
    moverIsWhite: ply % 2 === 1,
    isReviewedPlayer: ply % 2 === 1,
    fenBefore: "",
    fenAfter: "",
    whiteClockBefore: 90,
    blackClockBefore: 90,
    whiteClockAfter: 85,
    blackClockAfter: 85,
    secondsSpent: 5,
    scoreBefore: 0.5,
    scoreAfter: ply / 10,
    engineBefore: 0.5,
    engineAfter: ply / 10,
    cost: 0,
    label: "cheap",
    k: null,
    candidateCount: null,
    narrowness: "inapplicable",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
  };
}

const FRAMES = [frame(1), frame(2), frame(3), frame(4)];

function Harness({ initial = null }: { initial?: number | null }) {
  const [selected, setSelected] = useState<number | null>(initial);
  return (
    <ScoreTimeline
      frames={FRAMES}
      selectedPly={selected}
      onSelect={setSelected}
    />
  );
}

describe("ScoreTimeline keyboard navigation", () => {
  it("exposes one tab stop even for a long game", () => {
    const longGame = Array.from({ length: 200 }, (_, index) => frame(index + 1));
    render(
      <ScoreTimeline frames={longGame} selectedPly={100} onSelect={() => {}} />,
    );

    const points = screen.getAllByRole("button");
    expect(points).toHaveLength(200);
    expect(points.filter((point) => point.tabIndex === 0)).toHaveLength(1);
    expect(points[99]).toHaveAttribute("tabindex", "0");
  });

  it("makes the first point the entry point at the starting position", () => {
    render(<Harness />);
    const points = screen.getAllByRole("button");
    expect(points[0]).toHaveAttribute("tabindex", "0");
    expect(points.slice(1).every((point) => point.tabIndex === -1)).toBe(true);
  });

  it("moves focus and selection with Left and Right", async () => {
    render(<Harness initial={2} />);
    const points = screen.getAllByRole("button");
    points[1].focus();

    await userEvent.keyboard("{ArrowRight}");
    expect(points[2]).toHaveFocus();
    expect(points[2]).toHaveAttribute("aria-current", "true");

    await userEvent.keyboard("{ArrowLeft}");
    expect(points[1]).toHaveFocus();
    expect(points[1]).toHaveAttribute("aria-current", "true");
  });

  it("supports Home and End without bubbling into workspace shortcuts", async () => {
    const bubbled = vi.fn();
    render(
      <div onKeyDown={bubbled}>
        <Harness initial={2} />
      </div>,
    );
    const points = screen.getAllByRole("button");
    points[1].focus();

    await userEvent.keyboard("{End}");
    expect(points[3]).toHaveFocus();
    expect(points[3]).toHaveAttribute("aria-current", "true");
    expect(bubbled).not.toHaveBeenCalled();

    await userEvent.keyboard("{Home}");
    expect(points[0]).toHaveFocus();
    expect(points[0]).toHaveAttribute("aria-current", "true");
    expect(bubbled).not.toHaveBeenCalled();
  });

  it("keeps the trajectory visible but removes every tab stop while locked", () => {
    render(
      <ScoreTimeline
        frames={FRAMES}
        selectedPly={null}
        onSelect={() => {}}
        locked
      />,
    );

    const points = screen.getAllByRole("button");
    expect(points.every((point) => point.hasAttribute("disabled"))).toBe(true);
    expect(points.every((point) => point.tabIndex === -1)).toBe(true);
  });
});
