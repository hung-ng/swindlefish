import type { PracticalInput } from "@swindlefish/shared";
import { divergenceReason } from "../review/divergence";

/** The Lichess bar constant: the fixed, rating- and clock-blind reference. */
const LICHESS_K = 0.00368208;

/** The board has eight ranks, so the track has eight cells. */
export const CELLS = 8;

/** Expected score as the engine reading shows it: evaluation alone. */
export function engineBarScore(evalCp: number): number {
  return 1 / (1 + Math.exp(-LICHESS_K * evalCp));
}

function clampUnit(value: number): number {
  return Math.min(Math.max(value, 0), 1);
}

export function filledCells(score: number): number {
  return Math.round(clampUnit(score) * CELLS);
}

/** Below ten percentage points, the gap is not worth a sentence. */
const NOTABLE_GAP = 0.1;

export function disagreementNote(practical: number, engine: number): string | null {
  const gap = practical - engine;
  if (Math.abs(gap) < NOTABLE_GAP) return null;
  const points = Math.round(Math.abs(gap) * 100);
  const direction = gap > 0 ? "better" : "worse";
  return `For these two players on these clocks, ${points} points ${direction} than the engine reads it.`;
}

interface DivergenceBarProps {
  input: PracticalInput;
  practical: number;
}

/**
 * Put both readings on one track so agreement vanishes and divergence blooms.
 * Narrowness (k) is deliberately absent; it belongs with the move list.
 */
export function DivergenceBar({ input, practical }: DivergenceBarProps) {
  const engine = engineBarScore(input.evalCp);
  const filled = filledCells(practical);
  const note = disagreementNote(practical, engine);
  const reason = divergenceReason(input);
  const low = Math.min(practical, engine);
  const high = Math.max(practical, engine);

  return (
    <section className="divergence" aria-label="Position value">
      <div
        className="track"
        role="img"
        aria-label={`Practical reading ${Math.round(practical * 100)} percent, engine reading ${Math.round(engine * 100)} percent`}
      >
        <div
          className="tint"
          style={{ bottom: `${low * 100}%`, height: `${(high - low) * 100}%` }}
        />
        {Array.from({ length: CELLS }, (_, index) => (
          <div key={index} className={index < filled ? "cell is-filled" : "cell"} />
        ))}
        <div className="engine-rule" style={{ bottom: `${clampUnit(engine) * 100}%` }} />
      </div>

      <div className="readings">
        <p className="reading practical">
          <span className="bar-value">{Math.round(practical * 100)}</span>
          <span className="reading-label">for these players</span>
        </p>
        <p className="reading engine">
          <span className="bar-value">{Math.round(engine * 100)}</span>
          <span className="reading-label">engine</span>
        </p>
      </div>

      {note ? <p className="disagreement">{note}</p> : null}
      {reason ? <p className="reason">{reason}</p> : null}
    </section>
  );
}
