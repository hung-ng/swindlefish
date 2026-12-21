import type { Candidate } from "../engine/stockfish";
import { MULTI_PV } from "../engine/uci";
import type { HistoryFeatures } from "./featuresV4";
import { raw } from "./forecastV5";
import type { TreeModel } from "./trees";

/** Explicitly select the only history fields used by either model. */
export function humanContext(h: HistoryFeatures) {
  return {
    stm_rating: h.stm_rating,
    opp_rating: h.opp_rating,
    stm_clock: h.stm_clock,
    opp_clock: h.opp_clock,
    base_seconds: h.base_seconds,
    increment: h.increment,
    ply: h.ply,
  };
}

export function validPrediction(h: HistoryFeatures, candidates: readonly Candidate[]) {
  const history = humanContext(h);
  return (
    Object.values(history).every((x) => Number.isFinite(x) && x >= 0) &&
    history.stm_rating > 0 && history.opp_rating > 0 && Number.isInteger(history.ply) &&
    candidates.length >= 2 && candidates.length <= MULTI_PV &&
    candidates.every((c, i) => c.rank === i + 1 && Number.isFinite(c.evalCp)) &&
    new Set(candidates.map((c) => c.uci)).size === candidates.length
  );
}

export function predictionKey(fen: string, h: HistoryFeatures, candidates: readonly Candidate[]) {
  if (!validPrediction(h, candidates)) return;
  return JSON.stringify([fen, humanContext(h), candidates.map((c) => [c.uci, c.evalCp])]);
}

/** Use weights in engine rank order. A policy can leave mass outside the search. */
export function riskFromWeights(
  context: HistoryFeatures,
  losses: number[],
  weights: number[],
  tree: TreeModel,
  scale: number[],
): number {
  const total = weights.reduce((s, w) => s + w, 0);
  if (
    losses.length !== weights.length || !(total > 0) || !Number.isFinite(total) ||
    weights.some((w) => w < 0)
  ) throw new RangeError("Invalid candidate probabilities");
  const q = weights.map((w) => w / total);
  const logit = raw(tree, {
    ...context,
    safe_mass: q.reduce((s, w, i) => losses[i] <= 0.05 ? s + w : s, 0),
    top_mass: q[0],
    entropy: -q.reduce((s, w) => w > 0 ? s + w * Math.log(w) : s, 0),
    expected_drop: q.reduce((s, w, i) => s + w * losses[i], 0),
    likely_safe: Number(losses[q.indexOf(Math.max(...q))] <= 0.05),
  });
  const [slope, bias] = scale;
  return 1 / (1 + Math.exp(-(slope * logit + bias)));
}
