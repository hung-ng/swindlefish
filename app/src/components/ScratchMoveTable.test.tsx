import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { LABEL_COPY, type MoveLabel } from "../review/classification";
import type { ScratchMove } from "../review/scratchLine";
import { ScratchMoveTable } from "./ScratchMoveTable";

function move(
  ply: number,
  status: ScratchMove["evaluation"] = { status: "queued" },
): ScratchMove {
  return {
    id: `scratch-${ply}`,
    ply,
    moverIsWhite: ply % 2 === 1,
    uci: ply % 2 === 1 ? "e2e4" : "e7e5",
    san: ply % 2 === 1 ? "e4" : "e5",
    fenBefore: `before-${ply}`,
    fenAfter: `after-${ply}`,
    evaluation: status,
  };
}

function ready(label: MoveLabel, pointsLost: number): ScratchMove["evaluation"] {
  const input = {
    evalCp: 0,
    stmRating: 1500,
    oppRating: 1500,
    stmClock: 180,
    oppClock: 180,
    isMate: false,
  };
  return {
    status: "ready",
    evaluation: {
      before: input,
      after: input,
      scoreBefore: 0.5,
      scoreAfter: 0.5 - pointsLost / 100,
      cost: pointsLost / 100,
      classification: {
        label,
        symbol: LABEL_COPY[label].symbol,
        pointsLost,
        achievement: false,
      },
      k: 4,
      candidateCount: 20,
      narrowNote: null,
      wasNarrowWin: false,
      beforeCandidates: [],
      afterCandidates: [],
      terminal: null,
    },
  };
}

describe("ScratchMoveTable", () => {
  it("leaves White empty when exploration begins with Black", () => {
    const { container } = render(
      <ScratchMoveTable
        originLabel="18. Qd3"
        moves={[move(36), move(37), move(38)]}
        selectedIndex={null}
        onSelect={() => {}}
        onRetry={() => {}}
      />,
    );
    const firstRow = container.querySelector<HTMLTableRowElement>("tbody tr")!;
    expect(within(firstRow).getByRole("rowheader")).toHaveTextContent("18.");
    expect(firstRow.querySelectorAll("td")[0]).toBeEmptyDOMElement();
    expect(firstRow.querySelectorAll("td")[1]).toHaveTextContent("e5");
    expect(container.querySelectorAll("tbody tr")).toHaveLength(2);
  });

  it("fills both columns when exploration begins with White", () => {
    const { container } = render(
      <ScratchMoveTable
        originLabel="game start"
        moves={[move(37), move(38)]}
        selectedIndex={null}
        onSelect={() => {}}
        onRetry={() => {}}
      />,
    );
    const cells = container.querySelectorAll("tbody td");
    expect(cells[0]).toHaveTextContent("e4");
    expect(cells[1]).toHaveTextContent("e5");
  });

  it("names the origin without putting an exit control in the scrolling score", () => {
    render(
      <ScratchMoveTable
        originLabel="game start"
        moves={[move(1)]}
        selectedIndex={null}
        onSelect={() => {}}
        onRetry={() => {}}
      />,
    );
    expect(screen.getByText("Exploration")).toBeInTheDocument();
    expect(screen.getByText(/from game start/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Return to game" }))
      .not.toBeInTheDocument();
  });

  it("uses the same sparse annotation contract and reports selection", async () => {
    const onSelect = vi.fn();
    render(
      <ScratchMoveTable
        originLabel="game start"
        moves={[move(1, ready("good", 1)), move(2, ready("mistake", 14))]}
        selectedIndex={1}
        onSelect={onSelect}
        onRetry={() => {}}
      />,
    );
    expect(screen.queryByText("Good")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Mistake, 14 practical points lost")).toHaveTextContent("?");
    await userEvent.click(screen.getByRole("button", { name: /e4/i }));
    expect(onSelect).toHaveBeenCalledWith(0);
  });

  it("shows pending and failed states inside their cells", async () => {
    const onRetry = vi.fn();
    render(
      <ScratchMoveTable
        originLabel="game start"
        moves={[
          move(1, { status: "analyzing" }),
          move(2, { status: "failed", message: "worker stopped" }),
        ]}
        selectedIndex={null}
        onSelect={() => {}}
        onRetry={onRetry}
      />,
    );
    expect(screen.getByLabelText("Analysis pending")).toHaveTextContent("…");
    await userEvent.click(screen.getByRole("button", { name: "Retry analysis" }));
    expect(onRetry).toHaveBeenCalledWith(1);
    expect(screen.getByRole("button", { name: /^e5/ })).toHaveFocus();
  });
});
