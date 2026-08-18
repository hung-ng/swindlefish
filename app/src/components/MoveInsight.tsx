import { useEffect, useState } from "react";
import type { MoveClassification } from "../review/classification";
import { LABEL_COPY } from "../review/classification";
import type { ScratchMove } from "../review/scratchLine";
import type { MoveFrame } from "../review/timeline";
import { formatSpent } from "./MoveTable";

export interface MoveInsightData {
  san: string;
  moverIsWhite: boolean;
  moverName: string | null;
  classification: MoveClassification | null;
  cost: number | null;
  scoreBefore: number | null;
  scoreAfter: number | null;
  secondsSpent: number | null;
  narrowness:
    | { state: "narrow"; k: number; candidateCount: number }
    | { state: "none" }
    | { state: "inapplicable" }
    | { state: "pending" };
}

export function insightFromFrame(
  frame: MoveFrame,
  moverName: string | null,
): MoveInsightData {
  const narrowness: MoveInsightData["narrowness"] =
    frame.narrowness === "inapplicable"
      ? { state: "inapplicable" }
      : frame.narrowness === "pending"
        ? { state: "pending" }
        : frame.wasNarrowWin && frame.k !== null && frame.candidateCount !== null
          ? { state: "narrow", k: frame.k, candidateCount: frame.candidateCount }
          : { state: "none" };
  return {
    san: frame.san,
    moverIsWhite: frame.moverIsWhite,
    moverName,
    classification: frame.classification,
    cost: frame.cost,
    scoreBefore: frame.scoreBefore,
    scoreAfter: frame.scoreAfter,
    secondsSpent: frame.secondsSpent,
    narrowness,
  };
}

export function insightFromScratch(
  move: ScratchMove,
  moverName: string | null,
): MoveInsightData {
  const evaluation = move.evaluation.status === "ready"
    ? move.evaluation.evaluation
    : null;
  const narrowness: MoveInsightData["narrowness"] = evaluation === null
    ? { state: "pending" }
    : evaluation.wasNarrowWin && evaluation.k !== null
      ? {
          state: "narrow",
          k: evaluation.k,
          candidateCount: evaluation.candidateCount,
        }
      : { state: "none" };
  return {
    san: move.san,
    moverIsWhite: move.moverIsWhite,
    moverName,
    classification: evaluation?.classification ?? null,
    cost: evaluation?.cost ?? null,
    scoreBefore: evaluation?.scoreBefore ?? null,
    scoreAfter: evaluation?.scoreAfter ?? null,
    secondsSpent: null,
    narrowness,
  };
}

function percent(value: number | null): string {
  return value === null ? "Not ready" : `${Math.round(value * 100)}`;
}

function scoreChange(cost: number | null): string {
  if (cost === null) return "Not ready";
  const points = Math.round(cost * 100);
  return points === 0 ? "0" : `−${points}`;
}

/** Selected real or scratch move detail; score rows stay compact around it. */
export function MoveInsight({ data }: { data: MoveInsightData | null }) {
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    if (!expanded) return undefined;
    const close = (event: KeyboardEvent) => {
      if (event.key === "Escape") setExpanded(false);
    };
    document.addEventListener("keydown", close);
    return () => document.removeEventListener("keydown", close);
  }, [expanded]);

  if (data === null) {
    return (
      <section className="move-insight" aria-label="Current move">
        <p className="insight-context">Select a move to inspect it.</p>
      </section>
    );
  }

  const points = data.classification?.pointsLost ?? null;
  const phrase = data.classification
    ? `${LABEL_COPY[data.classification.label].name} · ${points} practical ${points === 1 ? "point" : "points"} lost`
    : null;
  const narrow = data.narrowness.state === "narrow" ? data.narrowness : null;

  return (
    <section className="move-insight" aria-label="Current move">
      <p className="insight-line">
        <span className="insight-san">{data.san}</span>
        {data.classification === null ? (
          <span className="move-cost-phrase is-pending">Evaluation pending</span>
        ) : null}
        {narrow ? (
          <span className="move-narrow-phrase">
            narrow {narrow.k}/{narrow.candidateCount}
          </span>
        ) : null}
        {phrase !== null ? (
          <span className={`move-cost-phrase ${data.classification!.label}`}>
            {phrase}
          </span>
        ) : null}
        <span className="insight-mover">
          {data.moverName ?? (data.moverIsWhite ? "White" : "Black")}
          {data.secondsSpent !== null
            ? ` · ${formatSpent(data.secondsSpent)} spent`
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
          aria-label={`Why ${data.san} changed the practical score`}
        >
          <dl className="insight-figures">
            <div>
              <dt>Practical score before</dt>
              <dd className="num">{percent(data.scoreBefore)}</dd>
            </div>
            <div>
              <dt>Practical score after</dt>
              <dd className="num">{percent(data.scoreAfter)}</dd>
            </div>
            <div>
              <dt>Score change</dt>
              <dd className="num">{scoreChange(data.cost)}</dd>
            </div>
            {narrow ? (
              <div>
                <dt>Moves that held the win</dt>
                <dd className="num">{narrow.k} of {narrow.candidateCount}</dd>
              </div>
            ) : null}
          </dl>
          {data.narrowness.state === "inapplicable" ? (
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
