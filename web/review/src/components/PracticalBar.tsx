/** The Lichess bar constant — the fixed, rating- and clock-blind reference. */
const LICHESS_K = 0.00368208;

/** Expected score as the engine bar shows it: eval alone. */
export function engineBarScore(evalCp: number): number {
  return 1 / (1 + Math.exp(-LICHESS_K * evalCp));
}

function clampUnit(value: number): number {
  return Math.min(Math.max(value, 0), 1);
}

export function barHeights(
  practical: number,
  engine: number,
): { practical: string; engine: string } {
  return {
    practical: `${Math.round(clampUnit(practical) * 100)}%`,
    engine: `${Math.round(clampUnit(engine) * 100)}%`,
  };
}

/** Where the bars diverge is the whole point; below 10pp it is not worth a sentence. */
const NOTABLE_GAP = 0.1;

export function disagreementNote(practical: number, engine: number): string | null {
  const gap = practical - engine;
  if (Math.abs(gap) < NOTABLE_GAP) return null;
  const points = Math.round(Math.abs(gap) * 100);
  return gap > 0
    ? `For these players on these clocks, ${points} points better than the bar suggests.`
    : `For these players on these clocks, ${points} points worse than the bar suggests.`;
}

interface PracticalBarProps {
  practical: number;
  evalCp: number;
  k: number | null;
  isNarrow: boolean;
  candidateCount: number;
}

export function PracticalBar({
  practical,
  evalCp,
  k,
  isNarrow,
  candidateCount,
}: PracticalBarProps) {
  const engine = engineBarScore(evalCp);
  const heights = barHeights(practical, engine);
  const note = disagreementNote(practical, engine);

  return (
    <section className="bars" aria-label="Position value">
      <div className="bar-pair">
        <div className="bar-column">
          <div className="bar-track">
            <div className="bar-fill practical" style={{ height: heights.practical }} />
          </div>
          <span className="bar-label">Practical {heights.practical}</span>
        </div>
        <div className="bar-column">
          <div className="bar-track">
            <div className="bar-fill engine" style={{ height: heights.engine }} />
          </div>
          <span className="bar-label">Engine {heights.engine}</span>
        </div>
      </div>
      {isNarrow && k !== null ? (
        <p className="narrow-badge">
          Narrow — {k} of {candidateCount} moves hold the win
        </p>
      ) : null}
      {note ? <p className="disagreement">{note}</p> : null}
    </section>
  );
}
