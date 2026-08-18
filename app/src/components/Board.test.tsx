import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const ground = vi.hoisted(() => ({
  config: null as any,
  set: vi.fn(),
  setAutoShapes: vi.fn(),
  selectSquare: vi.fn(),
  destroy: vi.fn(),
}));
vi.mock("chessground", () => ({
  Chessground: vi.fn((_element, config) => {
    ground.config = config;
    return {
      set: ground.set,
      setAutoShapes: ground.setAutoShapes,
      selectSquare: ground.selectSquare,
      destroy: ground.destroy,
    };
  }),
}));

import { Board } from "./Board";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

describe("Board", () => {
  beforeEach(() => {
    ground.config = null;
    ground.set.mockClear();
    ground.setAutoShapes.mockClear();
    ground.selectSquare.mockClear();
    ground.destroy.mockClear();
  });

  it("configures legal destinations and reports a legal move", () => {
    const onMoveRequest = vi.fn();
    render(<Board fen={START} onMoveRequest={onMoveRequest} />);
    expect(ground.config.viewOnly).toBe(false);
    expect(ground.config.movable.dests.get("e2")).toContain("e4");
    ground.config.movable.events.after("e2", "e4");
    expect(onMoveRequest).toHaveBeenCalledWith({ from: "e2", to: "e4" });
  });

  it("stays view-only without an analysis callback", () => {
    render(<Board fen={START} />);
    expect(ground.config.viewOnly).toBe(true);
    expect(ground.config.drawable.autoShapes).toEqual([]);
  });

  it("recreates the board when exploration unlocks", () => {
    const onMoveRequest = vi.fn();
    const { rerender } = render(<Board fen={START} />);
    const lockedConfig = ground.config;

    rerender(<Board fen={START} onMoveRequest={onMoveRequest} />);

    expect(ground.destroy).toHaveBeenCalledTimes(1);
    expect(ground.config).not.toBe(lockedConfig);
    expect(ground.config.viewOnly).toBe(false);
    ground.config.movable.events.after("e2", "e4");
    expect(onMoveRequest).toHaveBeenCalledWith({ from: "e2", to: "e4" });
  });

  it("places a classification glyph on the destination square", () => {
    render(
      <Board
        fen={START}
        annotation={{ square: "e4", symbol: "?", tone: "negative" }}
      />,
    );
    expect(ground.config.drawable.autoShapes).toContainEqual({
      orig: "e4",
      label: { text: "?", fill: "#f1a49e" },
    });
  });

  it("keeps the preview arrow and classification label together", () => {
    render(
      <Board
        fen={START}
        previewMove="e2e4"
        annotation={{ square: "e4", symbol: "★", tone: "positive" }}
      />,
    );
    expect(ground.config.drawable.autoShapes).toEqual([
      { orig: "e2", dest: "e4", brush: "blue" },
      { orig: "e4", label: { text: "★", fill: "#8fa9ff" } },
    ]);
  });

  it("offers a focusable keyboard path for legal scratch moves", () => {
    const onMoveRequest = vi.fn();
    render(<Board fen={START} onMoveRequest={onMoveRequest} />);
    const board = screen.getByRole("group", { name: /Chess position/i });

    expect(board).toHaveAttribute("tabindex", "0");
    board.focus();
    // Cursor starts at a1. Move to e2, select the pawn, then move to e4.
    for (let step = 0; step < 4; step += 1) fireEvent.keyDown(board, { key: "ArrowRight" });
    fireEvent.keyDown(board, { key: "ArrowUp" });
    fireEvent.keyDown(board, { key: "Enter" });
    fireEvent.keyDown(board, { key: "ArrowUp" });
    fireEvent.keyDown(board, { key: "ArrowUp" });
    fireEvent.keyDown(board, { key: "Enter" });

    expect(onMoveRequest).toHaveBeenCalledWith({ from: "e2", to: "e4" });
  });

  it("lets keyboard users cancel a selected scratch origin", () => {
    render(<Board fen={START} onMoveRequest={() => {}} />);
    const board = screen.getByRole("group", { name: /Chess position/i });
    board.focus();
    fireEvent.keyDown(board, { key: "ArrowUp" });
    fireEvent.keyDown(board, { key: "Enter" });
    fireEvent.keyDown(board, { key: "Escape" });
    expect(ground.selectSquare).toHaveBeenLastCalledWith(null);
  });
});
