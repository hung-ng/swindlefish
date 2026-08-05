interface EvaluationRailProps {
  /** Practical expected score for the reviewed player, or null when unknown. */
  practical: number | null;
  /** Engine-derived expected score, reviewed player's perspective. */
  engine: number | null;
}

function clampUnit(value: number): number {
  return Math.min(Math.max(value, 0), 1);
}

function percent(value: number): string {
  return `${Math.round(value * 100)}`;
}

/**
 * Both readings on one vertical track beside the board.
 *
 * The practical reading sits beside, and never replaces, the engine reading
 * (018 §4.3). Both carry persistent numeric labels, so colour is supplementary
 * rather than the only way to tell them apart — which is also what keeps this
 * usable for a colour-blind reader (018 §10).
 *
 * Every reading is normalized to the reviewed player's perspective regardless of
 * whose turn it is in the displayed state; the caller does that conversion.
 */
export function EvaluationRail({ practical, engine }: EvaluationRailProps) {
  const label =
    practical === null || engine === null
      ? "Evaluation not yet available"
      : `Practical reading ${percent(practical)} percent, engine reading ${percent(engine)} percent`;

  return (
    <section className="evaluation-rail" aria-label="Position value">
      <div className="rail-track" role="img" aria-label={label}>
        {practical !== null ? (
          <div
            className="rail-practical"
            style={{ height: `${clampUnit(practical) * 100}%` }}
          />
        ) : null}
        {engine !== null ? (
          <div
            className="rail-engine-rule"
            style={{ bottom: `${clampUnit(engine) * 100}%` }}
          />
        ) : null}
      </div>
      <p className="rail-reading practical">
        <span className="num">{practical === null ? "—" : percent(practical)}</span>
        <span className="rail-label">you</span>
      </p>
      <p className="rail-reading engine">
        <span className="num">{engine === null ? "—" : percent(engine)}</span>
        <span className="rail-label">engine</span>
      </p>
    </section>
  );
}
