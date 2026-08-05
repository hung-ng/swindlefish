import type { Playback } from "../useReviewPlayback";

/**
 * Docked transport. Every control has an accessible name and a visible tooltip,
 * and targets are at least 44x44px (018 §10).
 */
export function MoveTransport({ playback }: { playback: Playback }) {
  const controls = [
    {
      label: "Start",
      hint: "Home",
      action: playback.first,
      disabled: !playback.canGoBack,
    },
    {
      label: "Previous move",
      hint: "Left arrow",
      action: playback.previous,
      disabled: !playback.canGoBack,
    },
    {
      label: playback.isPlaying ? "Pause" : "Play",
      hint: "Space",
      action: playback.togglePlay,
      disabled: !playback.canGoForward && !playback.isPlaying,
    },
    {
      label: "Next move",
      hint: "Right arrow",
      action: playback.next,
      disabled: !playback.canGoForward,
    },
    {
      label: "End",
      hint: "End",
      action: playback.last,
      disabled: !playback.canGoForward,
    },
  ];

  return (
    <div className="transport" role="group" aria-label="Move navigation">
      {controls.map((control) => (
        <button
          key={control.label}
          type="button"
          className="transport-button"
          title={`${control.label} (${control.hint})`}
          aria-label={`${control.label}, ${control.hint}`}
          disabled={control.disabled}
          onClick={control.action}
        >
          {control.label}
        </button>
      ))}
    </div>
  );
}
