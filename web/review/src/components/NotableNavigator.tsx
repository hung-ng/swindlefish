import type { Playback } from "../useReviewPlayback";

/**
 * Jump between turning points.
 *
 * Traversal stops on the reviewed player's costly, decisive, and narrow moves,
 * and additionally on *decisive* opponent moves — see `notable.ts` for why merely
 * costly opponent moves are excluded (018 §5.1).
 */
export function NotableNavigator({ playback }: { playback: Playback }) {
  return (
    <div className="notable-navigator" role="group" aria-label="Biggest swings">
      <button type="button" onClick={playback.toPreviousNotable}>
        ◀ Biggest swings
      </button>
      <button type="button" onClick={playback.toNextNotable}>
        Biggest swings ▶
      </button>
    </div>
  );
}
