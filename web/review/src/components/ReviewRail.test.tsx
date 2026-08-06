import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { MoveFrame } from "../review/timeline";
import { ReviewRail } from "./ReviewRail";

const PLAYBACK = {
  selectedPly: 1,
  select: () => {},
  first: () => {},
  previous: () => {},
  next: () => {},
  last: () => {},
  toNextNotable: () => {},
  toPreviousNotable: () => {},
  isPlaying: false,
  togglePlay: () => {},
  canGoBack: true,
  canGoForward: true,
};

const FRAME: MoveFrame = {
  ply: 1,
  san: "Qh5",
  uci: "d1h5",
  moverIsWhite: true,
  isReviewedPlayer: true,
  fenBefore: "",
  fenAfter: "",
  whiteClockBefore: 90,
  blackClockBefore: 90,
  whiteClockAfter: 85,
  blackClockAfter: 90,
  scoreBefore: 0.55,
  scoreAfter: 0.3,
  engineBefore: 0.6,
  engineAfter: 0.35,
  cost: 0.25,
  label: "decisive",
  k: 2,
  candidateCount: 20,
  narrowness: "known",
  narrowNote: "narrow: 2 of 20 moves held the win here",
  wasNarrowWin: true,
  threwNarrowWin: false,
};

describe("ReviewRail", () => {
  it("exposes three tabs with correct roles and selection", () => {
    // Plan 018 §10: tabs expose correct roles, selection, and keyboard behavior.
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        report={null}
        game={null}
        isComplete={false}
        progress={null}
      />,
    );
    const tabs = screen.getAllByRole("tab");
    expect(tabs).toHaveLength(3);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
  });

  it("defaults to the Moves tab", () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        report={null}
        game={null}
        isComplete={false}
        progress={null}
      />,
    );
    expect(screen.getByRole("tab", { name: /moves/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("opens the Position tab from the insight strip's Why action", async () => {
    // Plan 018 §5.1: a "Why?" action opens the Position tab.
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        report={null}
        game={null}
        isComplete={false}
        progress={null}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /why/i }));
    expect(screen.getByRole("tab", { name: /position/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("gates whole-game reporting on completion", async () => {
    // Plan 018 §5.3: whole-game figures stay unavailable until every
    // reviewed-player move has an honest grade; show progress, not a total.
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        report={{ games: 1, clockTax: 0.4, thrownNarrowWins: 0, worstGameId: "g1" }}
        game={null}
        isComplete={false}
        progress={{ done: 3, total: 10 }}
      />,
    );
    await userEvent.click(screen.getByRole("tab", { name: /game/i }));
    expect(screen.queryByText(/Clock Tax/)).not.toBeInTheDocument();
    expect(screen.getByText(/3 of 10/)).toBeInTheDocument();
  });
});
