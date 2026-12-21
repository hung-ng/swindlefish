import type { Candidate } from "../engine/stockfish";
import type { HumanPrediction } from "./human";
import { loadMistakeModel, mistakeRisk } from "./mistake";
import type { PracticalInput } from "./winprob";

let maia: typeof import("./maiaClient") | undefined;
let predict: typeof import("./human").humanPrediction | undefined;

export async function prepareMovePrediction(): Promise<void> {
  if (import.meta.env.VITE_SWINDLEFISH_POLICY === "human") {
    try {
      const module = await import("./human");
      await module.loadHumanModel();
      predict = module.humanPrediction;
      return;
    } catch (error) {
      console.warn("Using the standard mistake estimate.", error);
    }
  }
  if (import.meta.env.VITE_SWINDLEFISH_POLICY === "maia") {
    try {
      const module = await import("./maiaClient");
      await module.loadMaiaRisk();
      maia = module;
    } catch (error) {
      console.warn("Using the standard mistake estimate.", error);
    }
  }
  await loadMistakeModel();
}

export function prefetchMovePolicy(fen: string, rating: number | null) {
  return rating === null ? undefined : maia?.prefetchMaia(fen, rating);
}

export function movePrediction(
  input: PracticalInput,
  candidates: readonly Candidate[],
): { risk: number; moves?: HumanPrediction["moves"] } | undefined {
  if (predict) return predict(input, candidates);
  const full = maia?.maiaPrediction(input, candidates);
  if (full) return full;
  const risk = mistakeRisk(input, candidates);
  return risk === undefined ? undefined : { risk };
}
