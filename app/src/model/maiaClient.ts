import { USE_NNUE } from "../engine/evaluator";
import type { Candidate } from "../engine/stockfish";
import type { HumanPrediction } from "./human";
import { predictionKey, riskFromWeights } from "./predictionContext";
import { humanFeatures } from "./humanFeatures";
import type { TreeModel } from "./trees";
import type { PracticalInput } from "./winprob";

type Policy = Record<string, number>;
type Reply = { id: number; policy?: Policy; error?: string };
type Request = { key: string; finish: () => void; timer: ReturnType<typeof setTimeout> };

let model: { tree: TreeModel; scale: number[] } | undefined;
const cache = new Map<string, Policy>();
const results = new Map<string, HumanPrediction>();
const pending = new Map<number, Request>();
let worker: Worker | undefined;
let idle: ReturnType<typeof setTimeout> | undefined;
let serial = 0;
let unavailable = false;

export async function loadMaiaRisk() {
  const asset = USE_NNUE ? await import("./maiaRiskNNUE.json") : await import("./maiaRisk.json");
  model = asset.default as typeof model;
}

export function releaseMaia() {
  clearTimeout(idle);
  worker?.terminate();
  worker = undefined;
  for (const r of pending.values()) {
    clearTimeout(r.timer);
    r.finish();
  }
  pending.clear();
}

function disable(error: string) {
  unavailable = true;
  console.warn("Using the standard mistake estimate.", error);
  releaseMaia();
}

function receive({ data }: MessageEvent<Reply>) {
  const request = pending.get(data.id);
  if (!request) return;
  if (!data.policy || data.error) {
    disable(data.error ?? "No Maia probabilities");
    return;
  }
  if (cache.size >= 1024) cache.delete(cache.keys().next().value!);
  cache.set(request.key, data.policy);
  clearTimeout(request.timer);
  pending.delete(data.id);
  request.finish();
  if (!pending.size) idle = setTimeout(releaseMaia, 60000);
}

// Run alongside Stockfish. A failed optional prediction must never discard a valid search.
export async function prefetchMaia(fen: string, rating: number) {
  const key = JSON.stringify([fen, rating]);
  if (unavailable || !Number.isFinite(rating) || rating <= 0) return;
  const hit = cache.get(key);
  if (hit) {
    // The review may read this opening again after the later searches finish.
    cache.delete(key);
    cache.set(key, hit);
    return;
  }
  clearTimeout(idle);
  try {
    if (!worker) {
      const root = new URL(import.meta.env.BASE_URL, document.baseURI);
      worker = new Worker(new URL("maia/worker.mjs", root), { type: "module" });
      worker.onmessage = receive;
      worker.onerror = (event) => disable(event.message || "Maia worker failed");
      worker.onmessageerror = () => disable("Invalid Maia message");
    }
    const client = worker;
    const id = ++serial;
    await new Promise<void>((finish) => {
      const timer = setTimeout(() => disable("Maia prediction timed out"), 15000);
      pending.set(id, { key, finish, timer });
      client.postMessage({ id, fen, rating });
    });
  } catch (error) {
    disable(String(error));
  }
}

export function maiaPrediction(
  input: PracticalInput,
  candidates: readonly Candidate[],
): HumanPrediction | undefined {
  const { fen, history: h } = input;
  if (!model || !fen || !h || candidates.length < 2) return;
  const policy = cache.get(JSON.stringify([fen, h.stm_rating]));
  if (!policy) return;
  const key = predictionKey(fen, h, candidates);
  if (!key) return;
  const cached = results.get(key);
  if (cached) return cached;
  const weights = candidates.map((c) => policy[c.uci]);
  if (weights.some((w) => !Number.isFinite(w) || w < 0)) return;
  const total = weights.reduce((s, w) => s + w, 0);
  if (!(total > 0)) return;
  const x = humanFeatures(fen, h, candidates);
  if (!x) return;
  const risk = riskFromWeights(x.context, x.losses, weights, model.tree, model.scale);
  const moves = candidates.map((c, i) => ({
    uci: c.uci,
    san: x.san[i],
    probability: weights[i] / total,
  }));
  moves.sort((a, b) => b.probability - a.probability);
  const result = { risk, moves };
  if (results.size >= 512) results.clear();
  results.set(key, result);
  return result;
}
