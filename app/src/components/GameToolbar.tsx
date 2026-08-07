import { formatTimeControl } from "../review/gameMeta";

interface GameToolbarProps {
  white: string;
  black: string;
  timeControl: string | null;
  progress: { done: number; total: number } | null;
  isComplete: boolean;
  onFlip: () => void;
  onBack: () => void;
}

/**
 * The collapsed masthead.
 *
 * Fixed height by design: it must not change height as analysis progresses
 * (018 §4.1), because a toolbar that grows when a progress line appears would
 * resize the board underneath it mid-review.
 */
export function GameToolbar({
  white,
  black,
  timeControl,
  progress,
  isComplete,
  onFlip,
  onBack,
}: GameToolbarProps) {
  return (
    <header className="game-toolbar">
      <span className="toolbar-product">Swindlefish</span>
      <button type="button" className="toolbar-action" onClick={onBack}>
        Choose another game
      </button>
      <span className="toolbar-matchup">
        {white} vs {black}
        {timeControl ? ` · ${formatTimeControl(timeControl)}` : ""}
      </span>
      {/*
        A throttled live region rather than one announcement per completed
        search, which would flood assistive technology over a four-minute
        analysis (018 §8, §10).
      */}
      <span className="toolbar-progress num" role="status" aria-live="polite">
        {isComplete
          ? "Analysis complete"
          : progress
            ? `${progress.done} of ${progress.total}`
            : ""}
      </span>
      <button type="button" className="toolbar-action" onClick={onFlip}>
        Flip board
      </button>
    </header>
  );
}
