import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { CompletedGameSummary } from "../review/gameSummary";
import type { ReviewMoment } from "../review/moments";
import { GamePanel } from "./GamePanel";

function moment(ply: number, san: string, label: "great" | "blunder"): ReviewMoment {
  return {
    ply,
    san,
    moverIsWhite: true,
    classification: {
      label,
      symbol: label === "great" ? "!" : "??",
      pointsLost: label === "great" ? 0 : 38,
      achievement: label === "great",
    },
    polarity: label === "great" ? "positive" : "negative",
    cost: label === "great" ? 0 : 0.38,
    clockEffect: 0,
    threwNarrowWin: false,
    evidence: label === "great" ? "1 of 20 moves held" : "38 practical points lost",
  };
}

const MOMENTS = [
  moment(47, "Rxe6", "great"),
  moment(61, "Qf6", "blunder"),
  moment(69, "Kh2", "blunder"),
];

const SUMMARY: CompletedGameSummary = {
  headline: "You fought back, then one move decided it.",
  detail: "24.Rxe6 was the strongest positive turn; 31.Qf6 gave up 38 practical points.",
  moments: MOMENTS,
  labelCounts: {
    brilliant: 0,
    great: 1,
    best: 5,
    good: 3,
    inaccuracy: 2,
    mistake: 1,
    blunder: 2,
  },
  arc: [
    { ply: 47, san: "Rxe6", practical: 0.66, engine: 0.72, clockRatio: 0.45, moment: MOMENTS[0] },
    { ply: 61, san: "Qf6", practical: 0.28, engine: 0.62, clockRatio: 0.08, moment: MOMENTS[1] },
  ],
  clock: {
    averageEffect: 0.03,
    largestCost: {
      ply: 61,
      san: "Qf6",
      moverIsWhite: true,
      effect: 0.14,
      actualScore: 0.28,
      referenceScore: 0.42,
      actualClock: 8,
      referenceClock: 18,
    },
  },
};

describe("GamePanel", () => {
  it("shows only progress before the whole-game review is complete", () => {
    render(
      <GamePanel
        summary={null}
        isComplete={false}
        progress={{ done: 14, total: 61 }}
        onSelectMoment={() => {}}
      />,
    );
    expect(screen.getByText(/14 of 61 positions ready/)).toBeInTheDocument();
    expect(screen.queryByText("How the game turned")).not.toBeInTheDocument();
    expect(screen.queryByText("Move quality")).not.toBeInTheDocument();
  });

  it("leads with the story rather than cumulative Clock Tax", () => {
    render(<GamePanel summary={SUMMARY} isComplete progress={null} onSelectMoment={() => {}} />);
    const headings = screen.getAllByRole("heading").map((node) => node.textContent);
    expect(headings[0]).toBe("How the game turned");
    expect(screen.getByText("The reviewed player fought back, then one move decided it.")).toBeVisible();
    expect(screen.queryByText(/Cumulative Clock Tax/)).not.toBeInTheDocument();
    expect(screen.queryByText(/^Accuracy$/i)).not.toBeInTheDocument();
  });

  it.each([
    ["You recovered and found your way back.", "The reviewed player recovered after a setback."],
    ["You found the key moment and converted it.", "The reviewed player found the key moment and converted it."],
    ["You found the game's strongest positive turn.", "The reviewed player found the game's strongest positive turn."],
    ["The game stayed within a narrow practical range.", "The game stayed within a narrow practical range."],
  ])("keeps the viewer out of the headline %s", (headline, expected) => {
    render(<GamePanel summary={{ ...SUMMARY, headline }} isComplete progress={null} onSelectMoment={() => {}} />);
    expect(screen.getByText(expected)).toBeVisible();
  });

  it("explains the local comparison and its limits", async () => {
    render(<GamePanel summary={SUMMARY} isComplete progress={null} onSelectMoment={() => {}} />);
    await userEvent.click(screen.getByRole("button", { name: "How the clock comparison is measured" }));
    expect(screen.getByText(/up to ten seconds/)).toBeInTheDocument();
    expect(screen.getByText("+14 pts")).toBeInTheDocument();
    expect(screen.getByText(/cannot tell us/)).toBeInTheDocument();
  });

  it("offers the top three moments and the largest clock event as navigation", async () => {
    const onSelect = vi.fn();
    render(<GamePanel summary={SUMMARY} isComplete progress={null} onSelectMoment={onSelect} />);
    await userEvent.click(screen.getByRole("button", { name: /24\.Rxe6 Great find/ }));
    await userEvent.click(screen.getByRole("button", { name: /31\.Qf6$/ }));
    expect(onSelect).toHaveBeenNthCalledWith(1, 47);
    expect(onSelect).toHaveBeenNthCalledWith(2, 61);
  });

  it("renders all move-quality counts", () => {
    render(<GamePanel summary={SUMMARY} isComplete progress={null} onSelectMoment={() => {}} />);
    const quality = screen.getByRole("heading", { name: "Move quality" }).closest("section")!;
    expect(quality.querySelectorAll("dt")).toHaveLength(7);
    expect(within(quality).getByText("Brilliant")).toBeInTheDocument();
    expect(within(quality).getByText("Blunder")).toBeInTheDocument();
  });

  it("states when clock comparison is unavailable", () => {
    render(
      <GamePanel
        summary={{ ...SUMMARY, clock: null }}
        isComplete
        progress={null}
        onSelectMoment={() => {}}
      />,
    );
    expect(screen.getByText(/starting time was not published/)).toBeInTheDocument();
  });

  it("does not invent a clock cost when every effect is non-positive", () => {
    render(
      <GamePanel
        summary={{ ...SUMMARY, clock: { averageEffect: -0.02, largestCost: null } }}
        isComplete
        progress={null}
        onSelectMoment={() => {}}
      />,
    );
    expect(screen.getByText("No reviewed decision had a higher score with the comparison clock.")).toBeInTheDocument();
  });

  it("uses black-move notation for a black clock event", () => {
    const largestCost = {
      ...SUMMARY.clock!.largestCost!,
      ply: 62,
      san: "Nf6",
      moverIsWhite: false,
    };
    render(
      <GamePanel
        summary={{ ...SUMMARY, clock: { ...SUMMARY.clock!, largestCost } }}
        isComplete
        progress={null}
        onSelectMoment={() => {}}
      />,
    );

    expect(screen.getByRole("button", { name: "31...Nf6" })).toBeInTheDocument();
  });
});
