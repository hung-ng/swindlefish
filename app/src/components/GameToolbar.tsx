import { formatTimeControl } from "../review/gameMeta";
import { ViewLink } from "./ViewLink";

interface GameToolbarProps {
  white: string;
  black: string;
  timeControl: string | null;
  progress: { done: number; total: number } | null;
  isAnalyzing: boolean;
  soundOn: boolean;
  onToggleSound: () => void;
  onFlip: () => void;
  onBack: () => void;
  onHome: () => void;
  homeHref?: string;
}

function FlipIcon() {
  return (
    <svg
      className="toolbar-flip-icon"
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M7 7h10l-2.8-2.8M17 17H7l2.8 2.8" />
      <path d="M17 7l2.3 2.3M7 17l-2.3-2.3" />
    </svg>
  );
}

/* Drawn on the same 24x24 box as the transport glyphs, and aria-hidden for the
   same reason: the button carries the accessible name. */
function SoundIcon({ on }: { on: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="currentColor"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M4 9.5h3.2L12 5.6v12.8L7.2 14.5H4a.8.8 0 0 1-.8-.8v-3.4a.8.8 0 0 1 .8-.8z" />
      {on ? (
        <>
          <path
            d="M15.2 9.1a4 4 0 0 1 0 5.8"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
          <path
            d="M17.6 6.9a7.2 7.2 0 0 1 0 10.2"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
          />
        </>
      ) : (
        <path
          d="M15.5 9.5l5 5m0-5l-5 5"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinecap="round"
        />
      )}
    </svg>
  );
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
  isAnalyzing,
  soundOn,
  onToggleSound,
  onFlip,
  onBack,
  onHome,
  homeHref = "?view=home",
}: GameToolbarProps) {
  // A hairline along the toolbar's own bottom border, so the longest wait in the
  // product has a sense of pace without the row changing height (018 §4.1).
  const fraction =
    !isAnalyzing || progress === null || progress.total === 0
      ? null
      : progress.done / progress.total;
  const visualStatus =
    isAnalyzing && progress
      ? `Analyzing ${progress.done} / ${progress.total} positions`
      : isAnalyzing
        ? "Analyzing positions…"
        : "Analysis complete";
  const compactStatus =
    isAnalyzing && progress
      ? `Analyzing ${progress.done}/${progress.total}`
      : isAnalyzing
        ? "Analyzing…"
        : "Complete";

  return (
    <header className="game-toolbar">
      <ViewLink
        href={homeHref}
        className="toolbar-product"
        ariaLabel="Swindlefish home"
        translate="no"
        onNavigate={onHome}
      >
        Swindlefish
      </ViewLink>
      <button
        type="button"
        className="toolbar-action is-back"
        aria-label="Choose another game"
        onClick={onBack}
      >
        <span className="toolbar-action-long">Choose another game</span>
        <span className="toolbar-action-short" aria-hidden="true">
          Games
        </span>
      </button>
      <span className="toolbar-matchup">
        {white} vs {black}
        {timeControl ? ` · ${formatTimeControl(timeControl)}` : ""}
      </span>
      <span className="toolbar-progress num" aria-label={visualStatus}>
        <span className="toolbar-progress-long">{visualStatus}</span>
        <span className="toolbar-progress-short" aria-hidden="true">
          {compactStatus}
        </span>
      </span>
      {/* The spoken state changes only when the lock changes. The visible count
          may update after every search without flooding a screen reader. */}
      <span className="visually-hidden" role="status" aria-live="polite">
        {isAnalyzing
          ? "Analysis in progress. Move grades will appear as they are ready."
          : "Analysis complete. Move review is ready."}
      </span>
      <button
        type="button"
        className="toolbar-action is-icon"
        aria-pressed={soundOn}
        aria-label={soundOn ? "Turn move sounds off" : "Turn move sounds on"}
        title={soundOn ? "Turn move sounds off" : "Turn move sounds on"}
        onClick={onToggleSound}
      >
        <SoundIcon on={soundOn} />
      </button>
      <button
        type="button"
        className="toolbar-action is-flip"
        aria-label="Flip board"
        title="Flip board"
        onClick={onFlip}
      >
        <FlipIcon />
        <span className="toolbar-action-label">Flip board</span>
      </button>

      {fraction === null ? null : (
        <div
          className="toolbar-progress-rule"
          style={{ transform: `scaleX(${fraction})` }}
        />
      )}
    </header>
  );
}
