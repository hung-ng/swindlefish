import type { MoveFrame } from "../review/timeline";

/**
 * The compact current-move summary above the score.
 *
 * At the initial position it shows game context rather than a move judgment
 * (018 §5.1) — there is no move to judge, and inventing one would be the exact
 * dishonesty the rest of the plan is removing.
 */
export function MoveInsight({
  frame,
  onWhy,
}: {
  frame: MoveFrame | null;
  onWhy: () => void;
}) {
  if (frame === null) {
    return (
      <section className="move-insight" aria-label="Current move">
        <p className="insight-context">
          The starting position. Step forward to see what each move was worth.
        </p>
      </section>
    );
  }

  const mover = frame.isReviewedPlayer ? "You" : "Your opponent";

  return (
    <section className="move-insight" aria-label="Current move">
      <p className="insight-line">
        <span className="insight-san">{frame.san}</span>
        {frame.label !== null ? (
          <>
            <span className={`move-label ${frame.label}`}>{frame.label}</span>
            <span className="insight-cost num">
              −{Math.round((frame.cost ?? 0) * 100)}
            </span>
            <span className="insight-mover">{mover}</span>
          </>
        ) : (
          <span className="move-pending">not yet analysed</span>
        )}
      </p>
      {/* Narrowness is reviewed-player-only; an opponent move shows none at all. */}
      {frame.narrowness === "known" && frame.narrowNote ? (
        <p className="insight-narrow">{frame.narrowNote}</p>
      ) : null}
      <button type="button" className="insight-why" onClick={onWhy}>
        Why?
      </button>
    </section>
  );
}
