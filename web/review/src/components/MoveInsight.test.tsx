import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { MoveFrame } from "../review/timeline";
import { MoveInsight } from "./MoveInsight";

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
    label: "costly",
    k: null,
    candidateCount: null,
    narrowness: "pending",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
    ...overrides,
  };
}

describe("MoveInsight", () => {
  it("identifies the mover by name without claiming the viewer is a player", async () => {
    render(
      <MoveInsight
        frame={frame({ secondsSpent: 9 })}
        moverName="respects_55"
      />,
    );

    expect(screen.getByText(/respects_55 · 9.0s spent/)).toBeInTheDocument();
    expect(screen.queryByText(/\byou\b/i)).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /why/i }));
    expect(screen.getByText("Score change")).toBeInTheDocument();
    expect(screen.queryByText(/cost to/i)).not.toBeInTheDocument();
  });

  it("opens detail as an overlay instead of navigating away", async () => {
    render(<MoveInsight frame={frame()} moverName="respects_55" />);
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
    render(
      <MoveInsight
        frame={frame({ secondsSpent: 95 })}
        moverName="respects_55"
      />,
    );
    expect(screen.getByText(/1:35.0 spent/)).toBeInTheDocument();
  });

  it("shows narrowness in the header from the authoritative position state", () => {
    render(
      <MoveInsight
        frame={frame({
          cost: 0.28,
          label: "decisive",
          k: 2,
          candidateCount: 20,
          narrowness: "known",
          narrowNote: null,
          wasNarrowWin: true,
          threwNarrowWin: true,
        })}
        moverName="respects_55"
      />,
    );

    expect(screen.getByText(/narrow 2\/20/i)).toBeInTheDocument();
    expect(screen.getByText("threw 28")).toBeInTheDocument();
  });

  it("closes the detail overlay with Escape", async () => {
    render(<MoveInsight frame={frame()} moverName="respects_55" />);
    await userEvent.click(screen.getByRole("button", { name: "Why?" }));
    expect(screen.getByRole("region", { name: /why f6 changed/i })).toBeInTheDocument();

    await userEvent.keyboard("{Escape}");
    expect(
      screen.queryByRole("region", { name: /why f6 changed/i }),
    ).not.toBeInTheDocument();
  });

  it("shows a zero score change without a negative sign", async () => {
    render(
      <MoveInsight
        frame={frame({ cost: 0, label: "cheap" })}
        moverName="respects_55"
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /why/i }));
    expect(screen.getByText("0")).toBeInTheDocument();
    expect(screen.queryByText("−0")).not.toBeInTheDocument();
  });

  it("keeps narrowness out of the detail for an opponent move", async () => {
    // Reviewed-player-only, permanently — not a pending state.
    render(
      <MoveInsight
        frame={frame({ isReviewedPlayer: false, narrowness: "inapplicable" })}
        moverName="amiratou210913"
      />,
    );

    await userEvent.click(screen.getByRole("button", { name: /why/i }));

    expect(screen.queryByText(/moves that held the win/i)).not.toBeInTheDocument();
    expect(screen.getByText(/narrowness is measured for the reviewed player's moves only/i)).toBe(
      screen.getByText(/so it is not reported here/i),
    );
  });
});
