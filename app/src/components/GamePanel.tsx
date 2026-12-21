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

function practicalPoints(value: number): string {
  return `${Math.round(value * 100)} pts`;
}

// The frozen replay summaries address the player. A spectator can open any game.
function reviewHeadline(headline: string): string {
  return headline
    .replace(/^You /, "The reviewed player ")
    .replace("recovered and found your way back", "recovered after a setback");
}

/** Completed-game evidence, with every aggregate withheld until completion. */
export function GamePanel({
  summary,
  incompleteClocks,
  isComplete,
  progress,
  onSelectMoment,
}: {
  summary: CompletedGameSummary | null;
  incompleteClocks?: boolean;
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
        <p className="game-story-headline">{reviewHeadline(summary.headline)}</p>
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
          <p>
            {incompleteClocks
              ? "The clock comparison is unavailable because some moves have no recorded time."
              : "The clock comparison is unavailable because the game's starting time was not published."}
          </p>
        ) : (
          <>
            <p>
              Average change per decision <strong className="num">{signedPoints(summary.clock.averageEffect)}</strong>
            </p>
            {largestClockCost ? (
              <p>
                The largest increase was <strong className="num">{signedPoints(largestClockCost.effect)}</strong> at{" "}
                <button type="button" onClick={() => onSelectMoment(largestClockCost.ply)}>
                  {momentMoveName(largestClockCost)}
                </button>
                . The estimate rose from {practicalPoints(largestClockCost.actualScore)} with {Math.round(largestClockCost.actualClock)}s,
                to {practicalPoints(largestClockCost.referenceScore)} with {Math.round(largestClockCost.referenceClock)}s.
              </p>
            ) : (
              <p>No reviewed decision had a higher score with the comparison clock.</p>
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
                  Each comparison moves the player's clock up to ten seconds toward its starting time.
                  The position, ratings and opponent clock stay fixed.
                  We average these differences because several moves can reflect the same time pressure.
                  This estimate cannot tell us how the player would have played with more time.
                </p>
              </div>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}
