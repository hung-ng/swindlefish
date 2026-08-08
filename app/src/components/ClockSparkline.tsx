import type { ClockTrace } from "../review/clockTrace";

/*
 * Rendered at 52x14 the trace was the size of a text glyph and read as a stray
 * hairline between the columns. The shape is the whole point of showing it, so
 * it gets room and a filled area beneath the line — a mass reads at a glance
 * where a 1.5px stroke does not.
 */
const WIDTH = 76;
const HEIGHT = 22;
/** Half the stroke, so the line's own width never clips at the box's edges. */
const INSET = 1;

/**
 * The reviewed player's clock across the game, as a line.
 *
 * Descriptive, not graded: this draws the `%clk` readings and nothing else. The
 * shape is the point — a steady bleed and a single long think look completely
 * different, and that difference is what the picker is offering the reader.
 *
 * Scaled against the game's own starting clock, so a bullet game is not drawn as
 * a cliff beside a classical one. Without a known starting clock the trace is
 * scaled to its own maximum instead, which still states the shape honestly; only
 * the comparison between rows is lost, and that is stated by the missing figure
 * beside it rather than by a fabricated baseline.
 *
 * `aria-hidden`, because the low-water reading beside it carries the meaning to
 * a screen reader and a line of 40 clock values does not.
 */
export function ClockSparkline({ trace }: { trace: ClockTrace }) {
  const ceiling = trace.initialClock ?? Math.max(...trace.readings);
  // A dead-flat trace (a correspondence game read at one value, or a ceiling of
  // zero) would divide by zero; drawing it along the top is the honest picture.
  const span = ceiling > 0 ? ceiling : 1;

  const points = trace.readings.map((seconds, index) => {
    const fraction =
      trace.readings.length === 1 ? 1 : index / (trace.readings.length - 1);
    const x = INSET + fraction * (WIDTH - INSET * 2);
    const clamped = Math.min(Math.max(seconds, 0), span);
    const y = HEIGHT - INSET - (clamped / span) * (HEIGHT - INSET * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  // The area closes down to the baseline and back, so the fill sits under the
  // line rather than shading the space above it.
  const area = `${points.join(" ")} ${(WIDTH - INSET).toFixed(1)},${HEIGHT} ${INSET.toFixed(1)},${HEIGHT}`;

  return (
    <svg
      className="clock-spark"
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      width={WIDTH}
      height={HEIGHT}
      preserveAspectRatio="none"
      aria-hidden="true"
      focusable="false"
    >
      <polygon points={area} fill="currentColor" opacity="0.18" />
      <polyline
        points={points.join(" ")}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
