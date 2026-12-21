import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ClockTrace } from "../review/clockTrace";
import { ClockSparkline } from "./ClockSparkline";

function points(container: HTMLElement): Array<[number, number]> {
  const raw = container.querySelector("polyline")?.getAttribute("points") ?? "";
  return raw
    .split(" ")
    .filter(Boolean)
    .map((pair) => pair.split(",").map(Number) as [number, number]);
}

describe("ClockSparkline", () => {
  it("uses the observed range for increment-only games", () => {
    const trace = { readings: [3, 1, 2], low: 1, initialClock: 0 };
    const { container } = render(<ClockSparkline trace={trace} />);
    const [high, low, middle] = points(container);
    expect(high[1]).toBeLessThan(middle[1]);
    expect(middle[1]).toBeLessThan(low[1]);
  });

  it("draws one point per reading, left to right", () => {
    const trace: ClockTrace = {
      readings: [180, 120, 60, 5],
      low: 5,
      initialClock: 180,
    };
    const { container } = render(<ClockSparkline trace={trace} />);
    const drawn = points(container);

    expect(drawn).toHaveLength(4);
    const xs = drawn.map(([x]) => x);
    expect(xs).toEqual([...xs].sort((a, b) => a - b));
  });

  it("falls as the clock does: a full clock sits above an empty one", () => {
    const trace: ClockTrace = { readings: [180, 5], low: 5, initialClock: 180 };
    const { container } = render(<ClockSparkline trace={trace} />);
    const [[, firstY], [, lastY]] = points(container);

    // SVG y grows downward, so more time remaining is a smaller y.
    expect(firstY).toBeLessThan(lastY);
  });

  it("scales against the game's own starting clock, not the readings", () => {
    // A bullet game must not be drawn as a cliff beside a classical one: the
    // same readings under a larger starting clock sit lower in the box.
    const short: ClockTrace = { readings: [60, 30], low: 30, initialClock: 60 };
    const long: ClockTrace = { readings: [60, 30], low: 30, initialClock: 600 };

    const [[, shortY]] = points(render(<ClockSparkline trace={short} />).container);
    const [[, longY]] = points(render(<ClockSparkline trace={long} />).container);

    expect(longY).toBeGreaterThan(shortY);
  });

  it("still draws when the starting clock is unknown", () => {
    const trace: ClockTrace = { readings: [90, 20], low: 20, initialClock: null };
    const { container } = render(<ClockSparkline trace={trace} />);
    expect(points(container)).toHaveLength(2);
  });

  it("survives a single reading without dividing by zero", () => {
    const trace: ClockTrace = { readings: [42], low: 42, initialClock: 60 };
    const { container } = render(<ClockSparkline trace={trace} />);
    const drawn = points(container);
    expect(drawn).toHaveLength(1);
    expect(drawn[0].every(Number.isFinite)).toBe(true);
  });

  it("survives a starting clock of zero", () => {
    const trace: ClockTrace = { readings: [0, 0], low: 0, initialClock: 0 };
    const { container } = render(<ClockSparkline trace={trace} />);
    expect(points(container).flat().every(Number.isFinite)).toBe(true);
  });

  it("is hidden from assistive technology, which reads the low mark instead", () => {
    const trace: ClockTrace = { readings: [180, 5], low: 5, initialClock: 180 };
    const { container } = render(<ClockSparkline trace={trace} />);
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });
});
