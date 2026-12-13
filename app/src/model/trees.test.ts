import { describe, expect, it } from "vitest";
import { treesLogit, type TreeModel } from "./trees";

// Tree 0: a stump on feature 0 at 1.5 (NaN right). Tree 1: a stump on feature 1 at
// 0 (NaN left). Left children are the next node; leaves keep their value in `t`.
const MODEL: TreeModel = {
  format: "swindlefish-trees-2",
  features: ["a", "b"],
  baseline: 0.25,
  thresholds: [[1.5], [0]],
  trees: [
    { f: [0, -1, -1], t: [0, -1, 1], m: [0, 0, 0], r: [2, 0, 0] },
    { f: [1, -1, -1], t: [0, 0.5, -0.5], m: [1, 0, 0], r: [2, 0, 0] },
  ],
};

describe("treesLogit", () => {
  it("adds one leaf per tree to the baseline", () => {
    expect(treesLogit(MODEL, [1, -1])).toBeCloseTo(0.25 - 1 + 0.5, 12);
    expect(treesLogit(MODEL, [2, 3])).toBeCloseTo(0.25 + 1 - 0.5, 12);
  });

  it("goes left on equality", () => {
    expect(treesLogit(MODEL, [1.5, 0])).toBeCloseTo(0.25 - 1 + 0.5, 12);
  });

  it("routes NaN by each node's missing direction", () => {
    expect(treesLogit(MODEL, [Number.NaN, Number.NaN])).toBeCloseTo(0.25 + 1 + 0.5, 12);
  });

  it("rejects another format", () => {
    expect(() => treesLogit({ ...MODEL, format: "x" } as unknown as TreeModel, [0, 0])).toThrow();
  });
});
