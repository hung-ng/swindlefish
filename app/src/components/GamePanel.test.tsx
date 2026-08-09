import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { AccountReport } from "../review/report";
import { GamePanel } from "./GamePanel";

const report: AccountReport = {
  games: 1,
  clockTax: 4.6,
  thrownNarrowWins: 0,
  worstGameId: null,
};

describe("GamePanel", () => {
  it("uses plain wording while full game figures are still unavailable", () => {
    render(
      <GamePanel
        report={null}
        game={null}
        isComplete={false}
        progress={{ done: 3, total: 10 }}
      />,
    );

    expect(screen.getByText(/full game figures appear/i)).toBeInTheDocument();
    expect(screen.queryByText(/[—-]/)).toBeNull();
  });

  it("leads with the figure and one line, not a method paragraph", () => {
    render(<GamePanel report={report} game={null} isComplete={true} progress={null} />);
    expect(screen.getByText("4.6")).toBeInTheDocument();
    expect(
      screen.getByText(/points lost to your own clock rather than to the position/i),
    ).toBeInTheDocument();
    expect(screen.queryByText(/read twice per position/i)).not.toBeInTheDocument();
  });

  it("keeps the calibration caveat available behind the disclosure", () => {
    render(<GamePanel report={report} game={null} isComplete={true} progress={null} />);
    expect(screen.queryByText(/inherits the curve's calibration/i)).not.toBeInTheDocument();
  });

  it("reveals the full method on request", async () => {
    render(<GamePanel report={report} game={null} isComplete={true} progress={null} />);
    await userEvent.click(screen.getByRole("button", { name: /how this is measured/i }));
    expect(screen.getByText(/read twice per position/i)).toBeInTheDocument();
    expect(screen.getByText(/inherits the curve's calibration/i)).toBeInTheDocument();
  });
});
