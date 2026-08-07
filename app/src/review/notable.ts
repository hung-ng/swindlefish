import type { MoveFrame } from "./timeline";

/**
 * Whether a move is worth stopping on when traversing turning points.
 *
 * Asymmetric on purpose (018 §5.1). The reviewed player's costly, decisive, and
 * narrow moves all stop; of the opponent's, only *decisive* ones do — the point
 * where the game turned is notable whoever caused it, but stopping on merely
 * costly opponent moves would roughly double the stop count and bury the reviewed
 * player's own turning points, which is the asymmetry the product is protecting.
 */
export function isNotable(frame: MoveFrame): boolean {
  if (frame.label === null) return false;

  if (!frame.isReviewedPlayer) return frame.label === "decisive";

  if (frame.label === "costly" || frame.label === "decisive") return true;
  // `wasNarrowWin` rather than `k <= NARROW_MAX_K`: k counts moves above the
  // hold threshold, so it is 0 in any position nobody is winning. Testing it
  // alone would make every quiet cheap move a "turning point".
  return frame.narrowness === "known" && frame.wasNarrowWin;
}

/** The first notable ply strictly after `fromPly`, or null when there is none. */
export function nextNotable(frames: MoveFrame[], fromPly: number | null): number | null {
  const after = fromPly ?? 0;
  return frames.find((frame) => frame.ply > after && isNotable(frame))?.ply ?? null;
}

/** The last notable ply strictly before `fromPly`, or null when there is none. */
export function previousNotable(
  frames: MoveFrame[],
  fromPly: number | null,
): number | null {
  const before = fromPly ?? Number.POSITIVE_INFINITY;
  const candidates = frames.filter((frame) => frame.ply < before && isNotable(frame));
  return candidates.length > 0 ? candidates[candidates.length - 1].ply : null;
}
