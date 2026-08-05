import type { MoveFrame } from "../review/timeline";

function percent(value: number | null): string {
  return value === null ? "—" : `${Math.round(value * 100)}`;
}

/**
 * The expanded before/after story for the selected move.
 *
 * Observations only. No alternative moves, no engine lines — and for an opponent
 * move this is the stricter constraint: the panel explains what their move cost
 * and must not drift into what they could have played instead (018 §5.2).
 */
export function PositionPanel({ frame }: { frame: MoveFrame | null }) {
  if (frame === null) {
    return (
      <div className="position-panel">
        <p className="method-note">Select a move to see what it was worth.</p>
      </div>
    );
  }

  return (
    <div className="position-panel">
      <dl className="position-figures">
        <div>
          <dt>Practical score before</dt>
          <dd className="num">{percent(frame.scoreBefore)}</dd>
        </div>
        <div>
          <dt>Practical score after</dt>
          <dd className="num">{percent(frame.scoreAfter)}</dd>
        </div>
        <div>
          <dt>Cost to {frame.isReviewedPlayer ? "you" : "your opponent"}</dt>
          <dd className="num">
            {frame.cost === null ? "—" : `−${Math.round(frame.cost * 100)}`}
          </dd>
        </div>
        {frame.narrowness === "known" ? (
          <div>
            <dt>Moves that held the win</dt>
            <dd className="num">
              {frame.k} of {frame.candidateCount}
            </dd>
          </div>
        ) : null}
      </dl>
      {frame.narrowness === "inapplicable" ? (
        <p className="method-note">
          Narrowness is measured for your own moves only, so it is not reported here.
        </p>
      ) : null}
    </div>
  );
}
