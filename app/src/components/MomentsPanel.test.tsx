import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { ReviewMoment } from "../review/moments";
import { MomentsPanel } from "./MomentsPanel";

const MOMENT: ReviewMoment = {
  ply: 47,
  san: "Rxe6",
  moverIsWhite: true,
  classification: {
    label: "great",
    symbol: "!",
    pointsLost: 0,
    achievement: true,
  },
  polarity: "positive",
  cost: 0,
  clockEffect: 0,
  threwNarrowWin: false,
  evidence: "1 of 20 moves held the position",
};

describe("MomentsPanel", () => {
  it("uses a fully descriptive button name and selects the position", async () => {
    const onSelect = vi.fn();
    render(<MomentsPanel moments={[MOMENT]} onSelect={onSelect} />);
    await userEvent.click(screen.getByRole("button", {
      name: /24\.Rxe6, Great find, no practical points lost, 1 of 20 moves held/i,
    }));
    expect(onSelect).toHaveBeenCalledWith(47);
    expect(screen.getByText("Inspect position")).toBeVisible();
  });

  it("does not pad an empty review", () => {
    render(<MomentsPanel moments={[]} onSelect={() => {}} />);
    expect(screen.getByText("No major turning points in this game.")).toBeInTheDocument();
  });

  it("keeps moments visible but disables inspection while locked", async () => {
    const onSelect = vi.fn();
    render(<MomentsPanel moments={[MOMENT]} onSelect={onSelect} locked />);
    const moment = screen.getByRole("button", { name: /24\.Rxe6, Great find/ });
    expect(moment).toBeDisabled();
    await userEvent.click(moment);
    expect(onSelect).not.toHaveBeenCalled();
  });
});
