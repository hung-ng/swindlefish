import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EvaluationRail, EvaluationReadings } from "./EvaluationRail";

describe("EvaluationRail", () => {
  it("states which piece color belongs at the bottom while retaining both readings", () => {
    const { container, rerender } = render(
      <EvaluationRail practical={0.7} engine={0.6} bottomSide="white" />,
    );

    const track = container.querySelector(".rail-track");
    expect(track).toHaveClass("is-white-bottom");
    expect(container.querySelector(".rail-practical")).toHaveStyle({ height: "70%" });
    expect(container.querySelector(".rail-engine-rule")).toHaveStyle({ bottom: "60%" });

    rerender(<EvaluationRail practical={0.3} engine={0.4} bottomSide="black" />);
    expect(track).toHaveClass("is-black-bottom");
    expect(container.querySelector(".rail-practical")).toHaveStyle({ height: "30%" });
    expect(container.querySelector(".rail-engine-rule")).toHaveStyle({ bottom: "40%" });
  });

  it("uses words instead of dash placeholders while readings are unavailable", () => {
    render(<EvaluationReadings practical={null} engine={null} bottomSide="white" />);

    expect(screen.getAllByText("Not ready")).toHaveLength(2);
    expect(screen.queryByText(/[—-]/)).toBeNull();
  });
});
