import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { GameToolbar } from "./GameToolbar";

function renderToolbar(overrides = {}) {
  return render(
    <GameToolbar
      white="Alice"
      black="bob"
      timeControl="600"
      progress={null}
      isAnalyzing={false}
      soundOn
      onToggleSound={() => {}}
      onFlip={() => {}}
      onBack={() => {}}
      onHome={() => {}}
      {...overrides}
    />,
  );
}

describe("GameToolbar", () => {
  it("shows a bare time control in minutes with an explicit zero increment", () => {
    renderToolbar();

    expect(screen.getByText("Alice vs bob · 10+0")).toBeInTheDocument();
    expect(screen.queryByText(/· 600$/)).not.toBeInTheDocument();
  });

  it("states the sound control's current state and toggles it", async () => {
    const onToggleSound = vi.fn();
    renderToolbar({ onToggleSound });

    const button = screen.getByRole("button", { name: "Turn move sounds off" });
    expect(button).toHaveAttribute("aria-pressed", "true");

    await userEvent.click(button);
    expect(onToggleSound).toHaveBeenCalledTimes(1);
  });

  it("uses the product name to return to the landing page", async () => {
    const onHome = vi.fn();
    renderToolbar({ onHome });

    await userEvent.click(
      screen.getByRole("link", { name: "Swindlefish home" }),
    );
    expect(onHome).toHaveBeenCalledTimes(1);
  });

  it("offers to turn sound back on when it is off", () => {
    renderToolbar({ soundOn: false });

    const button = screen.getByRole("button", { name: "Turn move sounds on" });
    expect(button).toHaveAttribute("aria-pressed", "false");
  });

  it("shows analysis progress as a rule, and drops it once complete", () => {
    const { container, rerender } = renderToolbar({
      isAnalyzing: true,
      progress: { done: 21, total: 84 },
    });

    expect(screen.getByText("Analyzing 21 / 84 positions")).toBeInTheDocument();
    const rule = container.querySelector(".toolbar-progress-rule");
    expect(rule).not.toBeNull();
    expect((rule as HTMLElement).style.transform).toBe("scaleX(0.25)");

    // The toolbar's height is load-bearing for the board, so the rule is an
    // overlay that appears and disappears without adding a row.
    rerender(
      <GameToolbar
        white="Alice"
        black="bob"
        timeControl="600"
        progress={{ done: 84, total: 84 }}
        isAnalyzing={false}
        soundOn
        onToggleSound={() => {}}
        onFlip={() => {}}
        onBack={() => {}}
        onHome={() => {}}
      />,
    );
    expect(screen.getByText("Analysis complete")).toBeInTheDocument();
    expect(
      screen.getByText("Analysis complete. Move review is ready."),
    ).toHaveClass("visually-hidden");
    expect(container.querySelector(".toolbar-progress-rule")).toBeNull();
  });
});
