interface WinProbCurveProps {
  evalCp: number | null;
  practicalScore: number | null;
}

const LICHESS_K = 0.00368208;
const MIN_CP = -1000;
const MAX_CP = 1000;
const WIDTH = 720;
const HEIGHT = 180;
const PADDING = { top: 14, right: 18, bottom: 30, left: 44 };

function lichessWinProb(cp: number): number {
  return 1 / (1 + Math.exp(-LICHESS_K * cp));
}

function xFor(cp: number): number {
  return PADDING.left + ((cp - MIN_CP) / (MAX_CP - MIN_CP)) * (WIDTH - PADDING.left - PADDING.right);
}

function yFor(probability: number): number {
  return PADDING.top + (1 - probability) * (HEIGHT - PADDING.top - PADDING.bottom);
}

export function WinProbCurve({ evalCp, practicalScore }: WinProbCurveProps) {
  const points: string[] = [];
  for (let cp = MIN_CP; cp <= MAX_CP; cp += 20) {
    points.push(`${xFor(cp).toFixed(1)},${yFor(lichessWinProb(cp)).toFixed(1)}`);
  }
  const clampedEval = evalCp === null ? null : Math.min(Math.max(evalCp, MIN_CP), MAX_CP);
  const markerX = clampedEval === null ? null : xFor(clampedEval);
  const markerY = practicalScore === null ? null : yFor(practicalScore);

  return (
    <section className="curve-panel" aria-labelledby="curve-heading">
      <div className="panel-title-row">
        <h3 id="curve-heading">Win probability</h3>
        <span>Lichess fixed reference</span>
      </div>
      <svg
        className="curve-chart"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label="Win probability against centipawn evaluation"
      >
        {[0, 0.5, 1].map((probability) => (
          <g key={probability}>
            <line
              x1={PADDING.left}
              x2={WIDTH - PADDING.right}
              y1={yFor(probability)}
              y2={yFor(probability)}
              className="chart-grid"
            />
            <text x={PADDING.left - 8} y={yFor(probability) + 4} textAnchor="end">
              {Math.round(probability * 100)}%
            </text>
          </g>
        ))}
        {[-1000, 0, 1000].map((cp) => (
          <text key={cp} x={xFor(cp)} y={HEIGHT - 8} textAnchor="middle">{cp}</text>
        ))}
        <polyline points={points.join(" ")} className="reference-curve" />
        {markerX !== null && markerY !== null ? (
          <g>
            <line x1={markerX} x2={markerX} y1={PADDING.top} y2={HEIGHT - PADDING.bottom} className="marker-line" />
            <circle cx={markerX} cy={markerY} r={5} className="curve-marker" />
          </g>
        ) : null}
      </svg>
      <p className="method-note">
        The reference ignores rating and clock; the marker pairs this evaluation with the fitted
        practical score.
      </p>
    </section>
  );
}
