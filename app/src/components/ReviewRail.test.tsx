import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { MoveFrame } from "../review/timeline";
import type { ReviewedGame } from "../review/verdict";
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
  classification: {
    label: "blunder",
    symbol: "??",
    pointsLost: 25,
    achievement: false,
  },
  k: 2,
  candidateCount: 20,
  narrowness: "known",
  narrowNote: "narrow: 2 of 20 moves held the win here",
  wasNarrowWin: true,
  threwNarrowWin: false,
};

const GAME: ReviewedGame = {
  id: "g1",
  initialClock: 90,
  result: "loss",
  positions: [{
    ply: FRAME.ply,
    input: {
      evalCp: 0,
      stmRating: 1800,
      oppRating: 1800,
      stmClock: 90,
      oppClock: 90,
    },
    graded: {
      cost: FRAME.cost!,
      scoreBefore: FRAME.scoreBefore!,
      scoreAfter: FRAME.scoreAfter!,
      baseLabel: "blunder",
      k: FRAME.k,
      candidateCount: FRAME.candidateCount!,
      narrowNote: FRAME.narrowNote,
    },
    classification: FRAME.classification,
    afterEvalCp: 0,
    moverIsWhite: true,
    isReviewedPlayer: true,
    wasNarrowWin: true,
    threwNarrowWin: false,
  }],
};

describe("ReviewRail", () => {
  it("offers stable Moments, Moves, and Game tabs", () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={null}
      />,
    );
    expect(screen.getAllByRole("tab")).toHaveLength(3);
    expect(screen.getByRole("tab", { name: /moments/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /moves/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /^game$/i })).toBeInTheDocument();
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

  it("defaults a completed review to Moments", () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        game={GAME}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete
        progress={null}
      />,
    );
    expect(screen.getByRole("tab", { name: /moments/i })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("opens a selected moment in Moves and updates the shared selection", async () => {
    const select = vi.fn();
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={{ ...PLAYBACK, select }}
        game={GAME}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete
        progress={null}
      />,
    );
    await userEvent.click(screen.getByRole("button", { name: /1\.Qh5, Blunder/ }));
    expect(select).toHaveBeenCalledWith(1);
    expect(screen.getByRole("tab", { name: /moves/i })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("heading", { name: "Move review" })).toHaveFocus();
  });

  it("does not override a user-selected tab when analysis completes", async () => {
    const props = {
      frames: [FRAME],
      playback: PLAYBACK,
      game: GAME,
      whiteName: "respects_55",
      blackName: "amiratou210913",
      progress: { done: 0, total: 1 },
    };
    const { rerender } = render(<ReviewRail {...props} isComplete={false} />);
    await userEvent.click(screen.getByRole("tab", { name: /^game$/i }));
    rerender(<ReviewRail {...props} isComplete progress={null} />);
    expect(screen.getByRole("tab", { name: /^game$/i })).toHaveAttribute("aria-selected", "true");
  });

  it("removes inactive panel controls from the tab order", async () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={{ done: 0, total: 1 }}
      />,
    );
    expect(screen.getByRole("button", { name: /previous swing/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: /^game$/i }));
    expect(screen.queryByRole("button", { name: /previous swing/i })).not.toBeInTheDocument();
    await userEvent.tab();
    expect(document.activeElement).not.toHaveAccessibleName(/previous swing/i);
  });

  it("expands Why inside Moves without changing tabs", async () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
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
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={{ done: 3, total: 10 }}
      />,
    );
    await userEvent.click(screen.getByRole("tab", { name: /^game$/i }));
    expect(screen.queryByText(/Clock Tax/)).not.toBeInTheDocument();
    expect(screen.getByText(/3 of 10/)).toBeInTheDocument();
  });

  it("withholds whole-game reporting until the engine run has finished", async () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={PLAYBACK}
        game={GAME}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete
        progress={{ done: 9, total: 10 }}
      />,
    );

    await userEvent.click(screen.getByRole("tab", { name: /^game$/i }));
    expect(screen.queryByText("How the game turned")).not.toBeInTheDocument();
    expect(screen.getByText(/9 of 10 positions ready/)).toBeInTheDocument();
  });

  it("withholds whole-game reporting when any arc point lacks evidence", async () => {
    const incompleteFrame = { ...FRAME, scoreAfter: null };
    render(
      <ReviewRail
        frames={[incompleteFrame]}
        playback={PLAYBACK}
        game={GAME}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete
        progress={null}
      />,
    );

    await userEvent.click(screen.getByRole("tab", { name: /^game$/i }));
    expect(screen.queryByText("How the game turned")).not.toBeInTheDocument();
    expect(screen.getByText(/Full game findings appear when analysis finishes/)).toBeInTheDocument();
  });

  it("keeps the score visible but disables move controls during analysis", () => {
    render(
      <ReviewRail
        frames={[FRAME]}
        playback={{
          ...PLAYBACK,
          locked: true,
          canGoBack: false,
          canGoForward: false,
        }}
        game={null}
        whiteName="respects_55"
        blackName="amiratou210913"
        isComplete={false}
        progress={{ done: 3, total: 10 }}
      />,
    );

    expect(screen.getByText(/Move review unlocks when all 10 positions are ready/))
      .toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Qh5/ })).toBeDisabled();
  });
});
