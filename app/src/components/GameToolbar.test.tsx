import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GameToolbar } from "./GameToolbar";

describe("GameToolbar", () => {
  it("shows a bare time control in minutes with an explicit zero increment", () => {
    render(
      <GameToolbar
        white="Alice"
        black="bob"
        timeControl="600"
        progress={null}
        isComplete
        onFlip={() => {}}
        onBack={() => {}}
      />,
    );

    expect(screen.getByText("Alice vs bob · 10+0")).toBeInTheDocument();
    expect(screen.queryByText(/· 600$/)).not.toBeInTheDocument();
  });
});
