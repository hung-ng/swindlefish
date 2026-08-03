import type { AccountReport as Report } from "../review/report";

/**
 * "2.3 points" invites the question "out of what?", and the honest answer is on
 * the same line: one game is worth one point, so N games is the denominator.
 */
function headline(report: Report): string {
  const games = `${report.games} game${report.games === 1 ? "" : "s"}`;
  if (report.clockTax >= 0) {
    return `${report.clockTax.toFixed(1)} of ${games} lost to the clock`;
  }
  return `${Math.abs(report.clockTax).toFixed(1)} of ${games} gained on the clock`;
}

export function AccountReport({ report }: { report: Report }) {
  return (
    <section className="account-report" aria-label="Account report">
      <p className="headline">
        <strong>Clock Tax:</strong> {headline(report)}
      </p>
      <p className="secondary">Thrown narrow wins: {report.thrownNarrowWins}</p>
      <p className="method-note">
        Clock Tax is what the clock alone cost you: the same fitted curve read twice
        per position, once at your actual time and once at the time you started with,
        with the evaluation and both ratings held fixed. It does not count points lost
        to the moves themselves — those are in the move list. A game is worth one
        point, so the figure is directly comparable to your score.
      </p>
    </section>
  );
}
