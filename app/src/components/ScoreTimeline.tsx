import type { MoveFrame } from "../review/timeline";

/**
 * The practical-score trajectory, docked below the score.
 *
 * Selecting a point is one of the navigation mechanisms that must all update the
 * same selected state (018 §5.1), so this reports a ply and owns nothing.
 */
export function ScoreTimeline({
  frames,
  selectedPly,
  onSelect,
}: {
  frames: MoveFrame[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
}) {
  const graded = frames.filter((frame) => frame.scoreAfter !== null);
  if (graded.length === 0) {
    return <div className="score-timeline is-empty" aria-hidden="true" />;
  }

  return (
    <div className="score-timeline" role="group" aria-label="Practical score timeline">
      {frames.map((frame) => (
        <button
          key={frame.ply}
          type="button"
          className={frame.ply === selectedPly ? "spark is-selected" : "spark"}
          style={{ height: `${(frame.scoreAfter ?? 0) * 100}%` }}
          aria-label={`Move ${frame.ply}, ${frame.san}, practical score ${
            frame.scoreAfter === null ? "unknown" : Math.round(frame.scoreAfter * 100)
          }`}
          onClick={() => onSelect(frame.ply)}
        />
      ))}
    </div>
  );
}
