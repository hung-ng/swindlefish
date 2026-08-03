import type { Baseline } from "../types";

interface BaselineStripProps {
  baselines: Baseline[];
  stratum?: number | null;
}

function formatValue(baseline: Baseline): string {
  if (baseline.value === null) return "—";
  if (baseline.key === "pressure") return `${(baseline.value * 100).toFixed(0)}%`;
  if (baseline.key === "ply") return baseline.value.toFixed(0);
  return baseline.value.toFixed(2);
}

export function BaselineStrip({ baselines, stratum }: BaselineStripProps) {
  return (
    <section className="baseline-panel" aria-labelledby="baseline-heading">
      <div className="panel-title-row">
        <h3 id="baseline-heading">Free baselines</h3>
        <span>always visible</span>
      </div>
      <div className="baseline-strip">
        {baselines.map((baseline) => (
          <div className="baseline-reading" key={baseline.key} title={baseline.note ?? undefined}>
            <span>{baseline.label}</span>
            <strong>{formatValue(baseline)}</strong>
            {baseline.scramble_auc !== null ? (
              <small>AUC {baseline.scramble_auc.toFixed(3)}</small>
            ) : null}
            {baseline.note ? <em>{baseline.note}</em> : null}
          </div>
        ))}
        {stratum !== null && stratum !== undefined ? (
          <div className="baseline-reading">
            <span>Clock stratum</span>
            <strong>{stratum + 1} / 4</strong>
            <small>ADR 011</small>
          </div>
        ) : null}
      </div>
      <p className="method-note">
        AUC values: severity-matched scramble sample, n=400/400. Within clock strata, the
        pipeline measured 0.626.
      </p>
    </section>
  );
}
