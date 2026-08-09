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
    // Both buttons previously read "Biggest swings", so the group announced the
      // same name twice and the two were distinguishable only by arrow position.
    <div className="notable-navigator" role="group" aria-label="Biggest swings">
      <button
        type="button"
        disabled={!playback.canGoPreviousNotable}
        onClick={playback.toPreviousNotable}
      >
        <span aria-hidden="true">◀ </span>Previous swing
      </button>
      <button
        type="button"
        disabled={!playback.canGoNextNotable}
        onClick={playback.toNextNotable}
      >
        Next swing<span aria-hidden="true"> ▶</span>
      </button>
    </div>
  );
}
