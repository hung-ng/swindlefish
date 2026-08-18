import { useState } from "react";
import { LABEL_COPY, type MoveLabel } from "../review/classification";
import type { CompletedGameSummary } from "../review/gameSummary";
import { momentMoveName } from "../review/moments";
import { GameArc } from "./GameArc";

const QUALITY_ORDER: MoveLabel[] = [
  "brilliant",
  "great",
  "best",
  "good",
  "inaccuracy",
  "mistake",
  "blunder",
];

function signedPoints(value: number): string {
  const points = Math.round(value * 100);
  return `${points > 0 ? "+" : ""}${points} pts`;
}

function clockCost(value: number): string {
  return `−${Math.round(value * 100)} pts`;
}

function practicalPoints(value: number): string {
  return `${Math.round(value * 100)} pts`;
}

/** Completed-game evidence, with every aggregate withheld until completion. */
export function GamePanel({
  summary,
  isComplete,
  progress,
  onSelectMoment,
}: {
  summary: CompletedGameSummary | null;
  isComplete: boolean;
  progress: { done: number; total: number } | null;
  onSelectMoment(ply: number): void;
}) {
  const [showMethod, setShowMethod] = useState(false);

  if (!isComplete || summary === null) {
    return (
      <div className="game-panel">
        <p className="figure-line">
          Full game findings appear when analysis finishes.
          {progress ? ` ${progress.done} of ${progress.total} positions ready.` : ""}
        </p>
      </div>
    );
  }

  const largestClockCost = summary.clock?.largestCost ?? null;

  return (
    <div className="game-panel">
      <section className="game-story" aria-labelledby="game-story-heading">
        <h2 id="game-story-heading">How the game turned</h2>
        <p className="game-story-headline">{summary.headline}</p>
        <p className="game-story-detail">{summary.detail}</p>
      </section>

      <GameArc points={summary.arc} onSelect={onSelectMoment} />

      <section className="game-moments" aria-labelledby="game-moments-heading">
        <h3 id="game-moments-heading">Review these moments</h3>
        {summary.moments.length > 0 ? (
          <ol>
            {summary.moments.slice(0, 3).map((moment) => (
              <li key={moment.ply}>
                <button
                  type="button"
                  aria-label={`${momentMoveName(moment)} ${LABEL_COPY[moment.classification.label].name}`}
                  onClick={() => onSelectMoment(moment.ply)}
                >
                  <span className="num">{momentMoveName(moment)}</span>
                  <span>{LABEL_COPY[moment.classification.label].name}</span>
                </button>
              </li>
            ))}
          </ol>
        ) : (
          <p>No major turning points met the review thresholds.</p>
        )}
      </section>

      <section className="game-quality" aria-labelledby="game-quality-heading">
        <h3 id="game-quality-heading">Move quality</h3>
        <dl>
          {QUALITY_ORDER.map((label) => (
            <div key={label} className={`is-${label}`}>
              <dt>{LABEL_COPY[label].name}</dt>
              <dd className="num">{summary.labelCounts[label]}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="game-clock" aria-labelledby="game-clock-heading">
        <h3 id="game-clock-heading">What the clock changed</h3>
        {summary.clock === null ? (
          <p>The clock comparison is unavailable because the game's starting time was not published.</p>
        ) : (
          <>
            <p>
              Average effect per decision: <strong className="num">{signedPoints(summary.clock.averageEffect)}</strong>
            </p>
            {largestClockCost ? (
              <p>
                The largest clock cost was <strong className="num">{clockCost(largestClockCost.effect)}</strong> at{" "}
                <button type="button" onClick={() => onSelectMoment(largestClockCost.ply)}>
                  {momentMoveName(largestClockCost)}
                </button>
                : {practicalPoints(largestClockCost.actualScore)} with {Math.round(largestClockCost.actualClock)}s,
                versus {practicalPoints(largestClockCost.referenceScore)} at the starting time.
              </p>
            ) : (
              <p>No reviewed decision had a positive clock cost.</p>
            )}

            <button
              type="button"
              className="disclosure"
              aria-expanded={showMethod}
              onClick={() => setShowMethod((value) => !value)}
            >
              How the clock comparison is measured
            </button>
            {showMethod ? (
              <div className="disclosure-body">
                <p className="method-note">
                  Cumulative Clock Tax: <span className="num">{signedPoints(summary.clock.cumulative)}</span>.
                  It sums separate per-position counterfactuals, so it can exceed one game point;
                  it is diagnostic evidence, not literal games lost.
                </p>
                <p className="method-note">
                  Each comparison reads the fitted curve at the actual clock and at the starting
                  clock while holding the position, ratings, and opponent clock fixed. This figure
                  inherits the curve's calibration rather than having been tested directly.
                </p>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
