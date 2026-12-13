"""Export a fitted `HistGradientBoostingClassifier` to compact arrays, and evaluate them.

The browser cannot load a pickle, so the curve v4 model ships as JSON. `predict_logit`
evaluates exactly that JSON, and the app's TypeScript evaluator is pinned to it by
goldens, so the shipped artifact and not the pickle is what every check measures.

Format `swindlefish-trees-2`:

- `thresholds[f]`: the sorted distinct split thresholds used on feature `f`. A split
  that sends every real value left (sklearn writes `inf`) uses `INF_THRESHOLD`.
- per tree, parallel arrays over nodes in depth-first order (root at 0):
  - `f`: feature index, or -1 for a leaf;
  - `t`: for an internal node, the index into `thresholds[f]`; for a leaf, its value;
  - `m`: 1 when a missing (NaN) value goes left;
  - `r`: the right child. The left child is always the next node, which sklearn's
    depth-first layout guarantees and `export_model` asserts.

A row goes left when `x <= thresholds[f][t]`. The logit is `baseline` plus one leaf
value per tree.
"""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

FORMAT = "swindlefish-trees-2"
# Larger than any feature value; stands in for sklearn's `inf`, which JSON cannot hold.
INF_THRESHOLD = 1e300


def _round(value: float, digits: int | None) -> float:
    return float(value) if digits is None else float(f"{value:.{digits}g}")


def export_model(
    model: HistGradientBoostingClassifier,
    features: tuple[str, ...],
    *,
    digits: int | None = None,
) -> dict:
    """Arrays for every tree. `digits` rounds leaf values and the baseline when set.

    Thresholds are never rounded: some equal training values exactly, and a
    rounded threshold would send those boundary values the other way. They sit in
    small per-feature tables, so full precision costs almost nothing.
    """
    if model.n_trees_per_iteration_ != 1:
        raise ValueError("binary classifiers only")
    raw_trees = []
    used: list[set[float]] = [set() for _ in features]
    for (predictor,) in model._predictors:
        nodes = predictor.nodes
        if nodes["is_categorical"].any():
            raise ValueError("categorical splits are not supported")
        leaf = nodes["is_leaf"].astype(bool)
        internal = np.flatnonzero(~leaf)
        if not (nodes["left"][internal] == internal + 1).all():
            raise ValueError("left child is not the next node; the format cannot hold this")
        thresholds = np.where(
            np.isinf(nodes["num_threshold"]), INF_THRESHOLD, nodes["num_threshold"]
        )
        for i in internal:
            used[int(nodes["feature_idx"][i])].add(float(thresholds[i]))
        raw_trees.append((nodes, leaf, thresholds))

    tables = [sorted(values) for values in used]
    index = [{v: k for k, v in enumerate(table)} for table in tables]
    trees = []
    for nodes, leaf, thresholds in raw_trees:
        f, t = [], []
        for i in range(len(nodes)):
            if leaf[i]:
                f.append(-1)
                t.append(_round(nodes["value"][i], digits))
            else:
                feature = int(nodes["feature_idx"][i])
                f.append(feature)
                t.append(index[feature][float(thresholds[i])])
        trees.append(
            {
                "f": f,
                "t": t,
                "m": nodes["missing_go_to_left"].astype(int).tolist(),
                "r": nodes["right"].astype(int).tolist(),
            }
        )
    return {
        "format": FORMAT,
        "features": list(features),
        "baseline": _round(float(np.ravel(model._baseline_prediction)[0]), digits),
        "thresholds": tables,
        "trees": trees,
    }


def predict_logit(exported: dict, x: np.ndarray) -> np.ndarray:
    """The logit of every row of `x` (columns in `exported["features"]` order)."""
    if exported.get("format") != FORMAT:
        raise ValueError(f"expected {FORMAT}")
    x = np.asarray(x, dtype=np.float64)
    tables = [np.asarray(table, dtype=np.float64) for table in exported["thresholds"]]
    out = np.full(x.shape[0], exported["baseline"], dtype=np.float64)
    rows = np.arange(x.shape[0])
    for tree in exported["trees"]:
        feature = np.asarray(tree["f"])
        slot = np.asarray(tree["t"], dtype=np.float64)
        missing_left = np.asarray(tree["m"], dtype=bool)
        right = np.asarray(tree["r"])
        # Resolve every internal node's threshold once.
        threshold = np.zeros(len(feature))
        for i in np.flatnonzero(feature >= 0):
            threshold[i] = tables[feature[i]][int(slot[i])]
        node = np.zeros(x.shape[0], dtype=np.int64)
        active = feature[node] >= 0
        while active.any():
            idx = rows[active]
            n = node[idx]
            v = x[idx, feature[n]]
            go_left = np.where(np.isnan(v), missing_left[n], v <= threshold[n])
            node[idx] = np.where(go_left, n + 1, right[n])
            active = feature[node] >= 0
        out += slot[node]
    return out


def guard_mate(score: np.ndarray, level_score: np.ndarray, mate_sign: np.ndarray) -> np.ndarray:
    """Keep mates ordered against the eval: a mate for the mover never scores below the
    non-mate position at the eval clamp on the same history, and being mated never
    scores above it. `level_score` is that non-mate score, row for row.

    `mate_sign` is not a monotone input, and without this the trees scored a mate below
    a +1000 non-mate eval on about a fifth of mate rows. The comparison only orders, so
    it works on logits and probabilities alike.
    """
    return np.where(
        mate_sign > 0,
        np.maximum(score, level_score),
        np.where(mate_sign < 0, np.minimum(score, level_score), score),
    )
