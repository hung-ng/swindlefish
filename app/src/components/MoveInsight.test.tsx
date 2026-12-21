import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LABEL_COPY, type MoveLabel } from "../review/classification";
import type { ScratchMove } from "../review/scratchLine";
import type { MoveFrame } from "../review/timeline";
import { insightFromFrame, insightFromScratch, MoveInsight } from "./MoveInsight";

function frame(overrides: Partial<MoveFrame> = {}): MoveFrame {
  return {
    ply: 1,
    san: "f6",
    uci: "f7f6",
    moverIsWhite: false,
    isReviewedPlayer: true,
    fenBefore: "",
    fenAfter: "",
    whiteClockBefore: null,
    blackClockBefore: null,
    whiteClockAfter: null,
    blackClockAfter: null,
    secondsSpent: null,
    scoreBefore: 0.47,
    scoreAfter: 0.37,
    engineBefore: null,
    engineAfter: null,
    cost: 0.1,
    classification: classified("inaccuracy", 10),
    k: null,
    candidateCount: null,
    narrowness: "pending",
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

function insight(overrides: Partial<MoveFrame> = {}, moverName = "respects_55") {
  return (
    <MoveInsight data={insightFromFrame(frame(overrides), moverName)} />
  );
}

describe("MoveInsight", () => {
  it("identifies full Maia and the experimental search depth in private reviews", async () => {
    const user = userEvent.setup();
    vi.stubEnv("VITE_SWINDLEFISH_EVAL", "nnue11");
    vi.stubEnv("VITE_SWINDLEFISH_POLICY", "maia");
    vi.stubEnv("VITE_SWINDLEFISH_CURVE", "v6.1");
    vi.resetModules();
    try {
      const { MoveInsight: Trial } = await import("./MoveInsight");
      const data = insightFromFrame(frame({
        likelyMoves: [
          { san: "e5", uci: "e7e5", probability: 0.75 },
          { san: "c5", uci: "c7c5", probability: 0.25 },
        ],
      }), "player");
      render(<Trial data={data} />);
      await user.click(screen.getByRole("button", { name: "Why?" }));
      expect(screen.getByText(/v6.1 and NNUE at depth 11/)).toBeVisible();
      expect(screen.getByText(/v3.4 when game history is unavailable/)).toBeVisible();
      expect(screen.getByText(/Maia estimates among the 2 moves/)).toBeVisible();
    } finally {
      vi.unstubAllEnvs();
      vi.resetModules();
    }
  });

  it.each(["estimated", "published"] as const)("explains %s Chess.com ratings", async (source) => {
    const user = userEvent.setup();
    render(<MoveInsight archiveRatings={source} data={insightFromFrame(frame(), "Bob")} />);
    await user.click(screen.getByRole("button", { name: "Why?" }));
    expect(screen.getByText(source === "estimated" ? /estimated from Chess.com/ : /reflect the result/)).toBeVisible();
    expect(screen.queryByText(/earlier ratings were unavailable/i)).toBeNull();
  });

  it("shows three likely moves and explains which moves the probabilities cover", async () => {
    const user = userEvent.setup();
    const likelyMoves = [
      { san: "Nf6", uci: "g8f6", probability: 0.72 },
      { san: "e5", uci: "e7e5", probability: 0.275 },
      { san: "c5", uci: "c7c5", probability: 0.004 },
      { san: "b5", uci: "b7b5", probability: 0.001 },
    ];
    const { rerender } = render(insight({ likelyMoves }));
    await user.click(screen.getByRole("button", { name: "Why?" }));
    expect(screen.getByRole("region", { name: "Likely moves before play" })).toBeVisible();
    expect(screen.getAllByRole("listitem").map((item) => item.textContent))
      .toEqual(["Nf672%", "e528%", "c5<1%"]);
    expect(screen.getByText("Estimates among the 4 moves searched.")).toBeVisible();
    expect(screen.queryByText(/Experimental review/)).toBeNull();
    rerender(insight());
    expect(screen.queryByText("Likely moves before play")).toBeNull();
  });

  it("separates pre-move mistake risk from the grade", async () => {
    const user = userEvent.setup();
    const { rerender } = render(insight({ mistakeRisk: 0.274 }));
    await user.click(screen.getByRole("button", { name: "Why?" }));
    expect(screen.getByText(/27% chance of a mistake/)).toBeVisible();
    rerender(insight());
    expect(screen.queryByText(/chance of a mistake/)).toBeNull();
  });

  it("gives the reviewed player's outcomes and identifies whose flag is at risk", async () => {
    const user = userEvent.setup();
    render(insight({ outcome: { win: 0.27, draw: 0.2, loss: 0.53, flag: 0.06 } }));
    await user.click(screen.getByRole("button", { name: "Why?" }));
    expect(screen.getByText(/27% chance to win, 20% to draw and 53% to lose/)).toBeVisible();
    expect(screen.getByText(/next player has a 6% chance of flagging/)).toBeVisible();
  });

  it("adapts ready and pending scratch moves without awarding an achievement", () => {
    const input = {
      evalCp: 0,
      stmRating: 1500,
      oppRating: 1500,
      stmClock: 180,
      oppClock: 180,
      isMate: false,
    };
    const ready: ScratchMove = {
      id: "scratch-1",
      ply: 1,
      moverIsWhite: true,
      uci: "e2e4",
      san: "e4",
      fenBefore: "before",
      fenAfter: "after",
      evaluation: {
        status: "ready",
        evaluation: {
          before: input,
          after: input,
          scoreBefore: 0.7,
          scoreAfter: 0.69,
          cost: 0.01,
          classification: classified("best", 1),
          k: 2,
          candidateCount: 20,
          narrowNote: null,
          wasNarrowWin: true,
          beforeCandidates: [],
          afterCandidates: [],
          terminal: null,
        },
      },
    };

    expect(insightFromScratch(ready, null)).toMatchObject({
      classification: { label: "best", achievement: false },
      narrowness: { state: "narrow", k: 2, candidateCount: 20 },
    });
    expect(insightFromScratch({ ...ready, evaluation: { status: "queued" } }, null).narrowness)
      .toEqual({ state: "pending" });
  });

  it("identifies the mover by name without claiming the viewer is a player", async () => {
    render(insight({ secondsSpent: 9 }));

    expect(screen.getByText(/respects_55 · 9.0s spent/)).toBeInTheDocument();
    expect(screen.queryByText(/\byou\b/i)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /why/i }));
    expect(screen.getByText("Move cost")).toBeInTheDocument();
    expect(screen.getByText(/Move cost holds the clocks fixed/)).toBeVisible();
    expect(screen.queryByText(/history/i)).toBeNull();
    expect(screen.queryByText(/cost to/i)).not.toBeInTheDocument();
  });

  it("opens detail as an overlay instead of navigating away", async () => {
    render(insight());
    expect(screen.queryByText(/practical score before/i)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /why/i }));

    expect(screen.getByText(/practical score before/i)).toBeInTheDocument();
    expect(screen.getByText("47")).toBeInTheDocument();
    expect(screen.getByText("37")).toBeInTheDocument();
    expect(
      screen.getByRole("region", { name: /why f6 changed/i }),
    ).toHaveClass("insight-popover");
  });

  it("shows time in the selected-move header", () => {
    render(insight({ secondsSpent: 95 }));
    expect(screen.getByText(/1:35.0 spent/)).toBeInTheDocument();
  });

  it("shows narrowness in the header from the authoritative position state", () => {
    render(
      insight({
          cost: 0.28,
          classification: classified("blunder", 28),
          k: 2,
          candidateCount: 20,
          narrowness: "known",
          narrowNote: null,
          wasNarrowWin: true,
          threwNarrowWin: true,
      }),
    );

    expect(screen.getByText(/narrow 2\/20/i)).toBeInTheDocument();
    expect(screen.getByText(/Blunder · 28 practical points lost/)).toBeInTheDocument();
  });

  it("closes the detail overlay with Escape", async () => {
    render(insight());
    const toggle = screen.getByRole("button", { name: "Why?" });
    await userEvent.click(toggle);
    const detail = screen.getByRole("region", { name: /why f6 changed/i });
    expect(toggle).toHaveAttribute("aria-controls", detail.id);
    await userEvent.tab();
    expect(detail).toHaveFocus();

    await userEvent.keyboard("{Escape}");
    expect(toggle).toHaveFocus();
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(
      screen.queryByRole("region", { name: /why f6 changed/i }),
    ).not.toBeInTheDocument();
  });

  it("shows a zero score change without a negative sign", async () => {
    render(insight({ cost: 0, classification: classified("good", 0) }));

    expect(screen.getByText(/Good · 0 practical points lost/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /why/i }));
    expect(screen.getByText("0")).toBeInTheDocument();
    expect(screen.queryByText("−0")).not.toBeInTheDocument();
  });

  it("keeps narrowness out of the detail for an opponent move", async () => {
    // Reviewed-player-only, permanently — not a pending state.
    render(insight(
      { isReviewedPlayer: false, narrowness: "inapplicable" },
      "amiratou210913",
    ));

    await userEvent.click(screen.getByRole("button", { name: /why/i }));

    expect(screen.queryByText(/moves that held the win/i)).not.toBeInTheDocument();
    expect(screen.getByText(/narrowness is measured for the reviewed player's moves only/i)).toBe(
      screen.getByText(/so it is not reported here/i),
    );
  });
});
