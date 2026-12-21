import type { Candidate } from "../src/engine/stockfish";
import type { HumanPrediction } from "../src/model/human";
import type { HistoryFeatures } from "../src/model/featuresV4";

export type Policy = Record<string, number>;

// Locked in docs/next-time.json and docs/next-warning.json before sampling.
export const slopes = [-0.18224380568503593, 0.1518155349846814];
export const warning = [0.7272065256569555, -0.7099051373887102, 1.1576146236231453, 1.0447051693315297];

export function clockOffset(version: string, site: string | undefined, x: HistoryFeatures) {
  if (version !== "v6.1" || site !== "lichess" || x.increment !== 0) return 0;
  const spent = (s: number) => Math.min(1, Math.max(0, 1 - s / 10));
  return slopes[0] * spent(x.stm_clock) + slopes[1] * spent(x.opp_clock);
}

const value = (cp: number) => 1 / (1 + Math.exp(-0.00368208 * Math.max(-1000, Math.min(1000, cp))));

export function refine(trial: HumanPrediction, lines: readonly Candidate[], policy: Policy): HumanPrediction {
  const values = Object.values(policy);
  if (values.some((p) => !Number.isFinite(p) || p < 0) ||
      Math.abs(values.reduce((a, b) => a + b, 0) - 1) > 1e-6 ||
      lines.some(({ uci }) => !Object.hasOwn(policy, uci))) return trial;
  const best = value(Math.max(...lines.map((line) => line.evalCp)));
  const listed = new Set(lines.map((line) => line.uci));
  let missing = 0, costly = 0, total = 0;
  for (const [uci, p] of Object.entries(policy)) if (!listed.has(uci)) missing += p;
  for (const line of lines) {
    total += policy[line.uci];
    if (best - value(line.evalCp) > 0.05) costly += policy[line.uci];
  }
  if (!(total > 0)) return trial;
  const p = Math.max(1e-5, Math.min(1 - 1e-5, trial.risk));
  const [slope, bias, omitted, loss] = warning;
  const z = slope * Math.log(p / (1 - p)) + bias + omitted * Math.sqrt(missing) + loss * Math.sqrt(costly);
  // Only the displayed probabilities condition on the search list.
  const moves = trial.moves.map((m) => ({ ...m, probability: policy[m.uci] / total }));
  moves.sort((a, b) => b.probability - a.probability);
  return { risk: 1 / (1 + Math.exp(-z)), moves };
}
