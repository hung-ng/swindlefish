/**
 * Evaluator for the tree models `winprob/trees.py:export_model` writes, format
 * `swindlefish-trees-2`.
 *
 * Each tree is parallel arrays over nodes in depth-first order, root at 0:
 * `f` is the feature (-1 for a leaf), `t` the index into `thresholds[f]` (or, for a
 * leaf, its value), `m` 1 when a missing value goes left, `r` the right child. The
 * left child is always the next node. A row goes left when `x <= threshold`; the
 * logit is the baseline plus one leaf value per tree.
 */

export interface TreeArrays {
  f: number[];
  t: number[];
  m: number[];
  r: number[];
}

export interface TreeModel {
  format: "swindlefish-trees-2";
  features: string[];
  baseline: number;
  thresholds: number[][];
  trees: TreeArrays[];
}

export function treesLogit(model: TreeModel, x: ArrayLike<number>): number {
  if (model.format !== "swindlefish-trees-2") {
    throw new Error(`unsupported tree format ${String(model.format)}`);
  }
  let z = model.baseline;
  for (const tree of model.trees) {
    let node = 0;
    let feature = tree.f[0];
    while (feature >= 0) {
      const v = x[feature];
      const goLeft = Number.isNaN(v)
        ? tree.m[node] === 1
        : v <= model.thresholds[feature][tree.t[node]];
      node = goLeft ? node + 1 : tree.r[node];
      feature = tree.f[node];
    }
    z += tree.t[node];
  }
  return z;
}
