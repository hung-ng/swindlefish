interface EvaluationRailProps {
  /** Practical expected score for the side at the bottom, or null when unknown. */
  practical: number | null;
  /** Engine-derived expected score, same perspective. */
  engine: number | null;
  /** Which side sits at the bottom of the board right now. */
  bottomSide: "white" | "black";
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
 * Both readings are stated for the side at the *bottom of the board*, which is
 * what makes the fill direction meaningful: the bar grows toward whoever is
 * winning from the viewer's own edge. Flipping the board therefore has to invert
 * the readings, and the caller does that conversion (022 §2.1). Labelling these
 * "you" was wrong on both counts — after a flip the bottom is the opponent, and
 * on an opponent's move the reading has already been normalized away from the
 * mover — so they name the two methods being compared instead.
 */
export function EvaluationRail({ practical, engine, bottomSide }: EvaluationRailProps) {
  const label =
    practical === null || engine === null
      ? "Evaluation not yet available"
      : `For ${bottomSide}, at the bottom of the board: practical reading ` +
        `${percent(practical)} percent, engine reading ${percent(engine)} percent`;

  return (
    <section className="evaluation-rail" aria-label="Position value">
      <div
        className={`rail-track is-${bottomSide}-bottom`}
        role="img"
        aria-label={label}
      >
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
    </section>
  );
}

/**
 * The numeric readings, docked under the board rather than on the bar.
 *
 * Split from the track so the bar itself can be a slim column matched to the
 * board's height, the way both reference clients size theirs (022 §1.4).
 */
export function EvaluationReadings({
  practical,
  engine,
  bottomSide,
}: EvaluationRailProps) {
  return (
    <p className="rail-readings">
      <span className="rail-reading practical">
        <span className="rail-label">practical</span>
        <span className="num">{practical === null ? "Not ready" : percent(practical)}</span>
      </span>
      <span className="rail-reading engine">
        <span className="rail-label">engine</span>
        <span className="num">{engine === null ? "Not ready" : percent(engine)}</span>
      </span>
      <span className="visually-hidden">for {bottomSide}</span>
    </p>
  );
}
