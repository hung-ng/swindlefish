import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { GameArcPoint } from "../review/gameSummary";
import { GameArc } from "./GameArc";

const POINTS: GameArcPoint[] = [
  {
    ply: 47,
    san: "Rxe6",
    practical: 0.66,
    engine: 0.72,
    clockRatio: 0.45,
    moment: null,
  },
  {
    ply: 61,
    san: "Qf6",
    practical: 0.44,
    engine: 0.62,
    clockRatio: 0.08,
    moment: {
      ply: 61,
      san: "Qf6",
      moverIsWhite: true,
      classification: { label: "blunder", symbol: "??", pointsLost: 38, achievement: false },
      polarity: "negative",
      cost: 0.38,
      clockEffect: 0.12,
      threwNarrowWin: false,
      evidence: "Played with 8s",
    },
  },
];

describe("GameArc", () => {
  it("offers focusable turning points and an equivalent text summary", async () => {
    const onSelect = vi.fn();
    render(<GameArc points={POINTS} onSelect={onSelect} />);
    expect(screen.getByText("Practical chances ranged from 44 to 66 points.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", {
      name: "Move 31 Qf6, practical 44, engine 62",
    }));
    expect(onSelect).toHaveBeenCalledWith(61);
  });

  it("keeps the drawing itself out of the accessibility tree", () => {
    const { container } = render(<GameArc points={POINTS} onSelect={() => {}} />);
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
    expect(screen.getAllByRole("button")).toHaveLength(1);
  });

  it("distinguishes an unknown clock from an empty clock", () => {
    const points = [POINTS[0], { ...POINTS[1], clockRatio: null }];
    const { container } = render(<GameArc points={points} onSelect={() => {}} />);
    const clockSegments = container.querySelectorAll<HTMLElement>(".game-arc-clock span");

    expect(clockSegments[1]).toHaveClass("is-unknown");
    expect(clockSegments[1].style.getPropertyValue("--clock-ratio")).toBe("");
    expect(screen.getByText("Clock unavailable")).toBeInTheDocument();
  });
});
