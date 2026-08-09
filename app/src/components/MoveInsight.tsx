import { useEffect, useState } from "react";
import type { MoveFrame } from "../review/timeline";
import { formatSpent } from "./MoveTable";

function percent(value: number | null): string {
  return value === null ? "Not ready" : `${Math.round(value * 100)}`;
}

function scoreChange(cost: number | null): string {
  if (cost === null) return "Not ready";
  const points = Math.round(cost * 100);
  return points === 0 ? "0" : `−${points}`;
}

/**
 * The current move, with its before/after detail one click away.
 *
 * The detail used to be a separate "Position" tab, which restated three
 * figures already on screen and made "Why?" a navigation away from the move
 * list the reader was working in. It opens as an anchored overlay instead, so
 * the score stays in place while its explanation is read.
 *
 * Observations only. No alternative moves, no engine lines — and for an
 * opponent move that is the stricter constraint: this explains what their move
 * cost and must not drift into what they could have played (018 §5.2).
 */
export function MoveInsight({
  frame,
  moverName,
}: {
  frame: MoveFrame | null;
  moverName: string | null;
}) {
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    if (!expanded) return undefined;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [expanded]);

  if (frame === null) {
    return (
      <section className="move-insight" aria-label="Current move">
        <p className="insight-context">
          The starting position. Step forward to see what each move was worth.
        </p>
      </section>
    );
  }

  const points = frame.cost === null ? null : Math.round(frame.cost * 100);
  const phrase =
    frame.label === null || points === null || frame.label === "cheap"
      ? null
      : frame.label === "decisive"
        ? `threw ${points}`
        : `cost ${points}`;
  const narrow =
    frame.narrowness === "known" &&
    frame.wasNarrowWin &&
    frame.k !== null &&
    frame.candidateCount !== null;

  return (
    <section className="move-insight" aria-label="Current move">
      <p className="insight-line">
        <span className="insight-san">{frame.san}</span>
        {narrow ? (
          <span className="move-narrow-phrase">
            <span aria-hidden="true">▲ </span>
            narrow {frame.k}/{frame.candidateCount}
          </span>
        ) : null}
        {phrase !== null ? (
          <span className={`move-cost-phrase ${frame.label}`}>{phrase}</span>
        ) : null}
        <span className="insight-mover">
          {moverName ?? (frame.moverIsWhite ? "White" : "Black")}
          {frame.secondsSpent !== null
            ? ` · ${formatSpent(frame.secondsSpent)} spent`
            : ""}
        </span>
      </p>

      <button
        type="button"
        className="insight-why"
        aria-expanded={expanded}
        onClick={() => setExpanded((value) => !value)}
      >
        {expanded ? "Hide detail" : "Why?"}
      </button>

      {expanded ? (
        <div
          className="insight-popover"
          role="region"
          aria-label={`Why ${frame.san} changed the practical score`}
        >
          <dl className="insight-figures">
            <div>
              <dt>Practical score before</dt>
              <dd className="num">{percent(frame.scoreBefore)}</dd>
            </div>
            <div>
              <dt>Practical score after</dt>
              <dd className="num">{percent(frame.scoreAfter)}</dd>
            </div>
            <div>
              <dt>Score change</dt>
              <dd className="num">{scoreChange(frame.cost)}</dd>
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
              Narrowness is measured for the reviewed player's moves only, so it is
              not reported here.
            </p>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
