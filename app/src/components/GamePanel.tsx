import { useState } from "react";
import type { AccountReport } from "../review/report";
import { gameVerdicts, type ReviewedGame } from "../review/verdict";

/**
 * Whole-game reporting, gated on completion.
 *
 * Figures stay unavailable until every reviewed-player move has an honest grade;
 * the tab shows progress instead of a provisional total (018 §5.3). Everything
 * here is scoped to the reviewed player — this is deliberately not a symmetric
 * two-sided report card (018 §1).
 */
export function GamePanel({
  report,
  game,
  isComplete,
  progress,
}: {
  report: AccountReport | null;
  game: ReviewedGame | null;
  isComplete: boolean;
  progress: { done: number; total: number } | null;
}) {
  const [showMethod, setShowMethod] = useState(false);

  if (!isComplete || report === null) {
    return (
      <div className="game-panel">
        <p className="figure-line">
          Whole-game figures appear once every one of your moves has been graded.
          {progress ? ` ${progress.done} of ${progress.total} analysed.` : ""}
        </p>
      </div>
    );
  }

  const verdicts = game ? gameVerdicts(game) : [];

  return (
    <div className="game-panel">
      <p className="headline">
        <span className="headline-figure num">{Math.abs(report.clockTax).toFixed(1)}</span>
        <span className="headline-label">Clock Tax</span>
      </p>
      <p className="secondary">
        Thrown narrow wins: <span className="num">{report.thrownNarrowWins}</span>
      </p>
      {verdicts.length > 0 ? (
        <ul className="verdicts">
          {verdicts.map((verdict) => (
            <li key={verdict}>{verdict}</li>
          ))}
        </ul>
      ) : null}

      <p className="figure-line">
        Points lost to your own clock rather than to the position.
      </p>

      <button
        type="button"
        className="disclosure"
        aria-expanded={showMethod}
        onClick={() => setShowMethod((value) => !value)}
      >
        How this is measured
      </button>

      {showMethod ? (
        <div className="disclosure-body">
          <p className="method-note">
            Clock Tax is what your <strong>own</strong> clock cost you: the same
            fitted curve read twice per position, once at your actual time and once
            at the time you started with, holding the position, both ratings and
            your opponent's clock fixed. Points lost to the moves themselves are in
            the move list.
          </p>
          <p className="method-note">
            This figure inherits the curve's calibration rather than having been
            tested directly.
          </p>
        </div>
      ) : null}
    </div>
  );
}
