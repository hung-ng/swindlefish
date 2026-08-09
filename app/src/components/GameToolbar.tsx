import { formatTimeControl } from "../review/gameMeta";
import { ViewLink } from "./ViewLink";

interface GameToolbarProps {
  white: string;
  black: string;
  timeControl: string | null;
  progress: { done: number; total: number } | null;
  isComplete: boolean;
  soundOn: boolean;
  onToggleSound: () => void;
  onFlip: () => void;
  onBack: () => void;
  onHome: () => void;
  homeHref?: string;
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
  isComplete,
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
    isComplete || progress === null || progress.total === 0
      ? null
      : progress.done / progress.total;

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
      <button type="button" className="toolbar-action" onClick={onFlip}>
        Flip board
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
