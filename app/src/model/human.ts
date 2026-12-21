import { USE_NNUE } from "../engine/evaluator";
import type { Candidate } from "../engine/stockfish";
import { predictionKey, riskFromWeights } from "./predictionContext";
import { humanFeatures } from "./humanFeatures";
import type { TreeModel } from "./trees";
import type { PracticalInput } from "./winprob";

export interface HumanPrediction {
  /** Estimated probability of a mistake, from the separate calibrated classifier. */
  readonly risk: number;
  /** Conditional on the searched moves, most probable first. */
  readonly moves: readonly {
    readonly uci: string;
    readonly san: string;
    readonly probability: number;
  }[];
}

interface Network {
  mean: Float32Array;
  std: Float32Array;
  bias: Float32Array;
  output: Float32Array;
  weights: Float32Array;
}

interface HumanModel {
  prior: Network;
  main: Network;
  priorColumns: number[];
  counts: number[];
  tree: TreeModel;
  scale: number[];
}

let model: HumanModel | undefined;
const cache = new Map<string, HumanPrediction>();

/** Arrays from human_v62.py use little-endian IEEE 754 single precision. */
function unpack({ width, columns, data }: { width: number; columns: number; data: string }): Network {
  const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
  const view = new DataView(bytes.buffer);
  const length = (columns + width) * 2 + columns * width;
  if (bytes.length !== length * 4) throw new Error("Incomplete human policy weights");
  const values = Float32Array.from({ length }, (_, i) => view.getFloat32(i * 4, true));
  let offset = 0;
  const take = (n: number) => {
    const start = offset;
    offset += n;
    return values.subarray(start, offset);
  };
  return {
    mean: take(columns),
    std: take(columns),
    bias: take(width),
    output: take(width),
    weights: take(columns * width),
  };
}

export async function loadHumanModel(): Promise<void> {
  if (model) return;
  const [{ default: policy }, { default: risk }] = await Promise.all([
    import("./humanWeights.json"),
    USE_NNUE ? import("./humanRiskNNUE.json") : import("./humanRisk.json"),
  ]);
  if (model) return;
  if (
    policy.counts.length !== 4096 ||
    policy.priorColumns.length !== policy.prior.columns ||
    policy.main.columns !== 89 ||
    risk.tree.format !== "swindlefish-trees-2" || risk.scale.length !== 2
  ) throw new Error("Incompatible human prediction weights");
  model = {
    prior: unpack(policy.prior),
    main: unpack(policy.main),
    counts: policy.counts,
    priorColumns: policy.priorColumns,
    tree: risk.tree as TreeModel,
    scale: risk.scale,
  };
}

const round = Math.fround;

function utility(net: Network, inputs: number[]) {
  const z = new Float32Array(net.bias.length);
  for (let i = 0; i < net.mean.length; i++) {
    const scaled = round(round(inputs[i] - net.mean[i]) / net.std[i]);
    const x = Math.max(-5, Math.min(5, scaled));
    for (let j = 0; j < z.length; j++) z[j] += x * net.weights[i * z.length + j];
  }
  let result = 0;
  for (let j = 0; j < z.length; j++) {
    const hidden = round(Math.tanh(round(z[j] + net.bias[j])));
    result += hidden * net.output[j];
  }
  return round(result);
}

function probabilities(model: HumanModel, rows: number[][]) {
  const logits = rows.map((row) => {
    const prior = utility(model.prior, model.priorColumns.map((i) => row[i]));
    return utility(model.main, [...row, prior]);
  });
  const best = Math.max(...logits);
  const odds = logits.map((v) => Math.exp(v - best));
  const total = odds.reduce((a, b) => a + b, 0);
  return odds.map((v) => v / total);
}

/** Predict from the board, ratings, clocks and complete pre-move MultiPV search. */
export function humanPrediction(
  input: PracticalInput,
  candidates: readonly Candidate[],
): HumanPrediction | undefined {
  const { fen, history: h } = input;
  if (!model || !fen || !h) return;
  const key = predictionKey(fen, h, candidates);
  if (!key) return;
  const cached = cache.get(key);
  if (cached) return cached;
  const x = humanFeatures(fen, h, candidates, model.counts);
  if (!x) return;

  const { context, rows, losses } = x;
  const weights = probabilities(model, rows);
  const risk = riskFromWeights(context, losses, weights, model.tree, model.scale);
  const moves = candidates.map(({ uci }, i) =>
    Object.freeze({ uci, san: x.san[i], probability: weights[i] }),
  );
  moves.sort((a, b) => b.probability - a.probability);
  const result = Object.freeze({ risk, moves: Object.freeze(moves) });
  if (cache.size >= 512) cache.clear();
  cache.set(key, result);
  return result;
}
