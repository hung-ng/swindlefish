import type { ReactNode } from "react";

export interface MoveNavigation {
  first(): void;
  previous(): void;
  next(): void;
  last(): void;
  togglePlay(): void;
  isPlaying: boolean;
  canFirst: boolean;
  canPrevious: boolean;
  canNext: boolean;
  canLast: boolean;
  canPlay: boolean;
}

/*
 * Glyphs are inline so they inherit `currentColor` and need no icon font. Each
 * is drawn on a 24x24 box and marked `aria-hidden`, because the button already
 * carries the accessible name (022 §2.3).
 */
function icon(paths: ReactNode): ReactNode {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="currentColor"
      aria-hidden="true"
      focusable="false"
    >
      {paths}
    </svg>
  );
}

/*
 * Play must not read as a second step-forward, so the two are deliberately
 * different shapes: play is a large hollow-less triangle spanning the box, while
 * the step arrows are smaller and paired with a bar for the skips.
 */

const SKIP_BACK = icon(
  <>
    {/* Bar on the left: motion stops against it. */}
    <path d="M6 5h2.2v14H6z" />
    <path d="M19 6.2v11.6a.6.6 0 0 1-.92.5l-8.6-5.8a.6.6 0 0 1 0-1l8.6-5.8a.6.6 0 0 1 .92.5z" />
  </>,
);

const STEP_BACK = icon(
  <path d="M16.5 6.2v11.6a.6.6 0 0 1-.93.5l-8.6-5.8a.6.6 0 0 1 0-1l8.6-5.8a.6.6 0 0 1 .93.5z" />,
);

/*
 * Enclosed so it cannot be mistaken for step-forward: at 18px two bare
 * triangles of slightly different size read as the same glyph, which is exactly
 * what the first pass got wrong.
 */
const PLAY = icon(
  <>
    <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.6" />
    <path d="M10 8.2v7.6a.5.5 0 0 0 .77.42l5.7-3.8a.5.5 0 0 0 0-.84l-5.7-3.8a.5.5 0 0 0-.77.42z" />
  </>,
);

/* Enclosed to match Play — the two share a button and must read as one control. */
const PAUSE = icon(
  <>
    <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.6" />
    <path d="M9.6 8.2h1.9v7.6H9.6z" />
    <path d="M12.5 8.2h1.9v7.6h-1.9z" />
  </>,
);

const STEP_FORWARD = icon(
  <path d="M7.5 6.2v11.6a.6.6 0 0 0 .93.5l8.6-5.8a.6.6 0 0 0 0-1l-8.6-5.8a.6.6 0 0 0-.93.5z" />,
);

const SKIP_FORWARD = icon(
  <>
    {/* Bar on the right: motion stops against it. */}
    <path d="M15.8 5H18v14h-2.2z" />
    <path d="M5 6.2v11.6a.6.6 0 0 0 .92.5l8.6-5.8a.6.6 0 0 0 0-1L5.92 5.7a.6.6 0 0 0-.92.5z" />
  </>,
);

/**
 * Docked transport. Every control has an accessible name and a visible tooltip,
 * and targets are at least 44x44px (018 §10).
 *
 * The glyph is the only visible affordance; the full label survives as the
 * accessible name and as the tooltip, so nothing is lost to a screen reader or
 * to a user hovering for a reminder (022 §2.3).
 */
export function MoveTransport({
  navigation,
  disabled = false,
}: {
  navigation: MoveNavigation;
  disabled?: boolean;
}) {
  const controls = [
    {
      label: "Start",
      hint: "Home",
      glyph: SKIP_BACK,
      action: navigation.first,
      disabled: !navigation.canFirst,
    },
    {
      label: "Previous move",
      hint: "Left arrow",
      glyph: STEP_BACK,
      action: navigation.previous,
      disabled: !navigation.canPrevious,
    },
    {
      label: navigation.isPlaying ? "Pause" : "Play",
      hint: "Space",
      glyph: navigation.isPlaying ? PAUSE : PLAY,
      action: navigation.togglePlay,
      disabled: !navigation.canPlay,
    },
    {
      label: "Next move",
      hint: "Right arrow",
      glyph: STEP_FORWARD,
      action: navigation.next,
      disabled: !navigation.canNext,
    },
    {
      label: "End",
      hint: "End",
      glyph: SKIP_FORWARD,
      action: navigation.last,
      disabled: !navigation.canLast,
    },
  ];

  return (
    <div
      className="transport"
      role="group"
      aria-label="Move navigation"
      aria-disabled={disabled || undefined}
    >
      {controls.map((control) => (
        <button
          key={control.label}
          type="button"
          className="transport-button"
          title={`${control.label} (${control.hint})`}
          aria-label={`${control.label}, ${control.hint}`}
          disabled={disabled || control.disabled}
          onClick={control.action}
        >
          {control.glyph}
        </button>
      ))}
    </div>
  );
}
