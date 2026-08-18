import type { Playback } from "../useReviewPlayback";

/**
 * Jump between turning points.
 *
 * Traversal stops on the reviewed player's achievements, mistakes, blunders,
 * and narrow wins, plus opponent blunders — see `notable.ts` for the asymmetry.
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
