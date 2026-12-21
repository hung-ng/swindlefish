import type { HistoryFeatures } from "./featuresV4";
import { treesLogit, type TreeModel } from "./trees";

type Specialist = { tree: TreeModel; calibration: number[] };
let model: Specialist | undefined;

export async function loadClockV62(): Promise<void> {
  model ??= (await import("./modelClockV62.json")).default as Specialist;
}

/** Probability that the mover flags before playing the next move. */
export function clockRiskV62(
  x: HistoryFeatures,
  baseline: (features: HistoryFeatures) => number,
): number {
  if (!model || !(x.stm_clock >= 0 && x.stm_clock < 3) || !Number.isFinite(x.opp_clock)) {
    return baseline(x);
  }
  const {
    tree,
    calibration: [scale, bias],
  } = model;
  const z = treesLogit(
    tree,
    tree.features.map((k) => Math.fround(x[k] ?? Number.NaN)),
  );
  // Giving the mover a third second must never increase the risk of flagging.
  const atThree = baseline({ ...x, stm_clock: 3 });
  return Math.max(atThree, 1 / (1 + Math.exp(-(scale * z + bias))));
}
