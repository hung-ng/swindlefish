import { useId, useRef, useState, type KeyboardEvent } from "react";
import { SEARCH_DEPTH, USE_NNUE } from "../engine/evaluator";
import type { ParsedGame } from "../lichess/pgn";
import { ACTIVE_CURVE } from "../model/curve";
import type { MoveClassification } from "../review/classification";
import { LABEL_COPY } from "../review/classification";
import type { ScratchMove } from "../review/scratchLine";
import type { MoveFrame } from "../review/timeline";
import { formatSpent } from "./MoveTable";

export interface MoveInsightData {
  scratch?: boolean;
  san: string;
  moverIsWhite: boolean;
  moverName: string | null;
  classification: MoveClassification | null;
  cost: number | null;
  scoreBefore: number | null;
  scoreAfter: number | null;
  outcome?: MoveFrame["outcome"];
  mistakeRisk?: number;
  likelyMoves?: MoveFrame["likelyMoves"];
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
    outcome: frame.outcome,
    mistakeRisk: frame.mistakeRisk,
    likelyMoves: frame.likelyMoves,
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
    scratch: true,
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
export function MoveInsight({ data, archiveRatings }: {
  data: MoveInsightData | null;
  archiveRatings?: ParsedGame["archiveRatings"];
}) {
  const [expanded, setExpanded] = useState(false);
  const toggle = useRef<HTMLButtonElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  const detailId = useId();

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    // Let the browser scroll the detail and activate the button with Space.
    // Neither action should trigger the review's playback shortcuts.
    if (event.currentTarget === detail.current || event.key === " ") event.stopPropagation();
    if (expanded && event.key === "Escape") {
      setExpanded(false);
      toggle.current?.focus();
    }
  }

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
    <>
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
          ref={toggle}
          type="button"
          className="insight-why"
          aria-expanded={expanded}
          aria-controls={expanded ? detailId : undefined}
          onBlur={(event) => {
            if (event.relatedTarget !== detail.current) setExpanded(false);
          }}
          onMouseDown={(event) => {
            // WebKit otherwise blurs the detail before the toggle receives its click.
            if (expanded) event.preventDefault();
          }}
          onKeyDown={onKeyDown}
          onClick={(event) => {
            event.currentTarget.focus();
            setExpanded((value) => !value);
          }}
        >
          {expanded ? "Hide detail" : "Why?"}
        </button>
      </section>

      {expanded ? (
        <div
          ref={detail}
          id={detailId}
          className="insight-popover"
          role="region"
          tabIndex={0}
          onBlur={(event) => {
            if (event.relatedTarget !== toggle.current) setExpanded(false);
          }}
          onKeyDown={onKeyDown}
          aria-label={`Why ${data.san} changed the practical score`}
        >
          {!data.scratch && (import.meta.env.MODE === "trial" || SEARCH_DEPTH === 11) && (
            <p className="method-note">
              Trial settings use {ACTIVE_CURVE} and {USE_NNUE ? "NNUE" : "classical Stockfish"} at depth {SEARCH_DEPTH}.
              {["v4", "v5", "v6", "v6.1"].includes(ACTIVE_CURVE) &&
                " Move grades use v3.4 when game history is unavailable."}
              {SEARCH_DEPTH === 11 && " Grades and narrow wins may differ at depth 12."}
            </p>
          )}
          {archiveRatings && (
            <p className="method-note">
              {archiveRatings === "estimated"
                ? "The opponent’s starting rating is estimated from Chess.com’s post-game ratings."
                : "This review uses Chess.com's published ratings, which can reflect the result."}
            </p>
          )}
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
              <dt>Move cost</dt>
              <dd className="num">{scoreChange(data.cost)}</dd>
            </div>
            {narrow ? (
              <div>
                <dt>Moves that held the win</dt>
                <dd className="num">{narrow.k} of {narrow.candidateCount}</dd>
              </div>
            ) : null}
          </dl>
          {data.likelyMoves && data.likelyMoves.length > 0 && (
            <section className="likely-moves" aria-label="Likely moves before play">
              <h4>Likely moves before play</h4>
              <ol>
                {data.likelyMoves.slice(0, 3).map(({ uci, san, probability }) => (
                  <li key={uci}>
                    <span>{san}</span>
                    <span className="likely-track" aria-hidden="true">
                      <span style={{ width: `${100 * probability}%` }} />
                    </span>
                    <span className="num">
                      {probability < 0.005 ? "<1" : percent(probability)}%
                    </span>
                  </li>
                ))}
              </ol>
              <small>
                {import.meta.env.VITE_SWINDLEFISH_POLICY === "maia" ? "Maia estimates" : "Estimates"} among the {data.likelyMoves.length} moves searched.
              </small>
            </section>
          )}
          {data.mistakeRisk !== undefined && (
            <p className="method-note">
              <strong>Before this move</strong>, the model estimated a {percent(data.mistakeRisk)}%
              chance of a mistake. A mistake here means the engine score fell
              by more than five points on a 100-point scale. Grades use the practical score.
            </p>
          )}
          {data.outcome && (
            <p className="method-note">
              The reviewed player has a {percent(data.outcome.win)}% chance to win,{" "}
              {percent(data.outcome.draw)}% to draw and {percent(data.outcome.loss)}% to lose.
              The next player has a {percent(data.outcome.flag)}% chance of flagging before moving.
            </p>
          )}
          <p className="method-note">
            {data.scratch
              ? "This variation keeps the clocks at the starting position of the line. The score uses no game history."
              : "Move cost holds the clocks fixed. The board score reflects the position after the move."}
          </p>
          {data.narrowness.state === "inapplicable" ? (
            <p className="method-note">
              Narrowness is measured for the reviewed player's moves only, so it is
              not reported here.
            </p>
          ) : null}
        </div>
      ) : null}
    </>
  );
}
