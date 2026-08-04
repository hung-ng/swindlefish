import type { AccountReport as Report } from "../review/report";

function headline(report: Report): string {
  const games = `${report.games} game${report.games === 1 ? "" : "s"}`;
  if (report.clockTax >= 0) {
    return `${report.clockTax.toFixed(1)} of ${games} lost to your own clock`;
  }
  return `${Math.abs(report.clockTax).toFixed(1)} of ${games} gained on your own clock`;
}

export function AccountReport({ report }: { report: Report }) {
  return (
    <section className="account-report" aria-label="Account report">
      <p className="headline">
        <span className="headline-figure num">{Math.abs(report.clockTax).toFixed(1)}</span>
        <span className="headline-label">Clock Tax</span>
      </p>
      <p className="secondary">{headline(report)}</p>
      <p className="secondary">
        Thrown narrow wins: <span className="num">{report.thrownNarrowWins}</span>
      </p>
      <p className="method-note">
        Clock Tax is what your <strong>own</strong> clock cost you: the same fitted
        curve read twice per position, once at your actual time and once at the time
        you started with, holding the position, both ratings and your opponent's clock
        fixed. It is not the whole gap between the two readings — it is one channel of
        it. Points lost to the moves themselves are in the move list. A game is worth
        one point, so the figure is directly comparable to your score.
      </p>
      <p className="method-note">
        This figure inherits the curve's calibration rather than having been tested
        directly.
      </p>
    </section>
  );
}
