import type { CSSProperties } from "react";
import type { GameArcPoint } from "../review/gameSummary";

function coordinate(index: number, total: number, score: number) {
  return {
    x: total <= 1 ? 50 : (index / (total - 1)) * 100,
    y: (1 - score) * 100,
  };
}

function polyline(points: GameArcPoint[], field: "practical" | "engine"): string {
  return points
    .map((point, index) => {
      const { x, y } = coordinate(index, points.length, point[field]);
      return `${x.toFixed(2)},${y.toFixed(2)}`;
    })
    .join(" ");
}

export function arcSummary(points: GameArcPoint[]): string {
  if (points.length === 0) return "No complete evaluation points are available.";
  const practical = points.map((point) => point.practical);
  const low = Math.round(Math.min(...practical) * 100);
  const high = Math.round(Math.max(...practical) * 100);
  return `Practical chances ranged from ${low} to ${high} points.`;
}

export function GameArc({
  points,
  onSelect,
}: {
  points: GameArcPoint[];
  onSelect(ply: number): void;
}) {
  const hasKnownClock = points.some((point) => point.clockRatio !== null);
  const hasUnknownClock = points.some((point) => point.clockRatio === null);
  return (
    <section className="game-arc" aria-labelledby="game-arc-heading">
      <h3 id="game-arc-heading">Practical and engine arc</h3>
      <p className="game-arc-summary">{arcSummary(points)}</p>
      {points.length > 0 ? (
        <>
          <div className="game-arc-plot">
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              <line className="game-arc-even" x1="0" y1="50" x2="100" y2="50" />
              <polyline className="game-arc-engine" points={polyline(points, "engine")} />
              <polyline className="game-arc-practical" points={polyline(points, "practical")} />
            </svg>
            <div className="game-arc-moments">
              {points.map((point, index) => {
                if (!point.moment) return null;
                const { x, y } = coordinate(index, points.length, point.practical);
                return (
                  <button
                    key={point.ply}
                    type="button"
                    className={`game-arc-marker is-${point.moment.polarity}`}
                    style={{ left: `${x}%`, top: `${y}%` }}
                    aria-label={
                      `Move ${Math.ceil(point.ply / 2)} ${point.san}, ` +
                      `practical ${Math.round(point.practical * 100)}, ` +
                      `engine ${Math.round(point.engine * 100)}`
                    }
                    onClick={() => onSelect(point.ply)}
                  />
                );
              })}
            </div>
          </div>
          <div className="game-arc-clock" aria-hidden="true">
            {points.map((point) => (
              <span
                key={point.ply}
                className={point.clockRatio === null ? "is-unknown" : undefined}
                style={point.clockRatio === null
                  ? undefined
                  : { "--clock-ratio": point.clockRatio } as CSSProperties}
              />
            ))}
          </div>
          <div className="game-arc-key" aria-hidden="true">
            <span className="is-practical">Practical</span>
            <span className="is-engine">Engine</span>
            {hasKnownClock ? <span className="is-clock">Clock remaining</span> : null}
            {hasUnknownClock ? <span className="is-clock-unknown">Clock unavailable</span> : null}
          </div>
        </>
      ) : null}
    </section>
  );
}
