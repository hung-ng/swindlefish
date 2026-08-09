import { useRef, type KeyboardEvent } from "react";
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
  locked = false,
}: {
  frames: MoveFrame[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
  locked?: boolean;
}) {
  const buttons = useRef(new Map<number, HTMLButtonElement>());
  const graded = frames.filter((frame) => frame.scoreAfter !== null);
  if (graded.length === 0) {
    return <div className="score-timeline is-empty" aria-hidden="true" />;
  }

  const activePly =
    frames.some((frame) => frame.ply === selectedPly)
      ? selectedPly
      : frames[0]?.ply ?? null;

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    let targetIndex: number | null = null;
    switch (event.key) {
      case "ArrowLeft":
        targetIndex = Math.max(0, index - 1);
        break;
      case "ArrowRight":
        targetIndex = Math.min(frames.length - 1, index + 1);
        break;
      case "Home":
        targetIndex = 0;
        break;
      case "End":
        targetIndex = frames.length - 1;
        break;
      default:
        return;
    }

    event.preventDefault();
    // The workspace binds the same keys to move navigation on `document`.
    // Owning them here avoids stepping twice from one press.
    event.stopPropagation();
    const target = frames[targetIndex];
    buttons.current.get(target.ply)?.focus();
    onSelect(target.ply);
  };

  return (
    <div
      className={locked ? "score-timeline is-locked" : "score-timeline"}
      role="group"
      aria-label="Practical score timeline"
      aria-disabled={locked || undefined}
    >
      {frames.map((frame, index) => (
        <button
          key={frame.ply}
          ref={(element) => {
            if (element) buttons.current.set(frame.ply, element);
            else buttons.current.delete(frame.ply);
          }}
          type="button"
          className={frame.ply === selectedPly ? "spark is-selected" : "spark"}
          style={{ height: `${(frame.scoreAfter ?? 0) * 100}%` }}
          tabIndex={!locked && frame.ply === activePly ? 0 : -1}
          disabled={locked}
          aria-current={frame.ply === selectedPly ? "true" : undefined}
          aria-label={`Move ${frame.ply}, ${frame.san}, practical score ${
            frame.scoreAfter === null ? "unknown" : Math.round(frame.scoreAfter * 100)
          }`}
          onClick={() => onSelect(frame.ply)}
          onKeyDown={(event) => onKeyDown(event, index)}
        />
      ))}
    </div>
  );
}
