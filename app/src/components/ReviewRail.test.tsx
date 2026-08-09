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
  canGoNextNotable: false,
  canGoPreviousNotable: false,
  locked: false,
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
  secondsSpent: 5,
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
  it("offers two tabs: the moves and the whole-game summary", () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        report={null}
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={null}
      />,
    );
    expect(screen.getAllByRole("tab")).toHaveLength(2);
    expect(screen.getByRole("tab", { name: /moves/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /summary/i })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /position/i })).not.toBeInTheDocument();
    // Distinctly named: two controls both called "Biggest swings" announced the
    // same name twice and were separable only by the arrow glyph.
    expect(screen.getByRole("button", { name: /previous swing/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /next swing/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /previous swing/i })).toBeDisabled();
    expect(screen.getByRole("button", { name: /next swing/i })).toBeDisabled();
  });

  it("defaults to the Moves tab", () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        report={null}
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={null}
      />,
    );
    expect(screen.getByRole("tab", { name: /moves/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("expands Why inside Moves without changing tabs", async () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        report={null}
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={null}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /why/i }));
    expect(screen.getByText(/practical score before/i)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /moves/i })).toHaveAttribute(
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
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={{ done: 3, total: 10 }}
      />,
    );
    await userEvent.click(screen.getByRole("tab", { name: /summary/i }));
    expect(screen.queryByText(/Clock Tax/)).not.toBeInTheDocument();
    expect(screen.getByText(/3 of 10/)).toBeInTheDocument();
  });

  it("explains why move controls are locked during analysis", () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={{ ...PLAYBACK, locked: true }}
        report={null}
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={{ done: 3, total: 10 }}
      />,
    );

    expect(
      screen.getByText(/move review unlocks when all 10 positions are ready/i),
    ).toBeInTheDocument();
    expect(
      screen.getAllByRole("button", { name: /Qh5/ }).every((button) =>
        button.hasAttribute("disabled"),
      ),
    ).toBe(true);
  });
});
