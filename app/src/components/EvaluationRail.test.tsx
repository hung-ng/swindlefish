import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EvaluationRail, EvaluationReadings } from "./EvaluationRail";

describe("EvaluationRail", () => {
  it.each([
    [0, 1, "0%", "100%"],
    [0.5, 0.5, "50%", "50%"],
    [0.625, 0.375, "62.5%", "37.5%"],
    [-0.5, 1.5, "0%", "100%"],
  ] as const)("places scores %s and %s on the track", (practical, engine, height, bottom) => {
    const { container } = render(
      <EvaluationRail practical={practical} engine={engine} bottomSide="white" />,
    );

    expect(container.querySelector(".rail-practical")).toHaveStyle({ height });
    expect(container.querySelector(".rail-engine-rule")).toHaveStyle({ bottom });
  });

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
});

describe("EvaluationReadings", () => {
  it.each([
    [0.52, 0.5, "52", "50"],
    [0.705, 0.504, "71", "50"],
    [0.294, 0.506, "29", "51"],
  ] as const)("labels both scores for %s and %s", (practical, engine, practicalText, engineText) => {
    const { container } = render(
      <EvaluationReadings practical={practical} engine={engine} bottomSide="white" />,
    );

    expect(container.querySelector(".practical .num")?.textContent).toBe(practicalText);
    expect(container.querySelector(".engine .num")?.textContent).toBe(engineText);
  });

  it("uses words instead of dash placeholders while readings are unavailable", () => {
    render(<EvaluationReadings practical={null} engine={null} bottomSide="white" />);

    expect(screen.getAllByText("Not ready")).toHaveLength(2);
    expect(screen.queryByText(/[—-]/)).toBeNull();
  });
});
