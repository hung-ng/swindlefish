import { formatClock } from "../review/divergence";
import { materialFrom, type PieceKind } from "../review/material";

const SYMBOLS: Record<PieceKind, string> = {
  q: "♛",
  r: "♜",
  b: "♝",
  n: "♞",
  p: "♟",
};

const ORDER: PieceKind[] = ["q", "r", "b", "n", "p"];

interface PlayerStripProps {
  name: string;
  /** Null when the source published no rating — rendered "Unknown", never 1500. */
  rating: number | null;
  /** Null when the source published no clock for this state. */
  clock: number | null;
  isWhite: boolean;
  /** The displayed position, which is what captured material is read from. */
  fen: string;
}

/**
 * Identity, rating, captured material, and clock for one player.
 *
 * Unknown source metadata renders as "Unknown" (018 §4.2). The model's internal
 * fallbacks live in `toModelInput` and must never reach this component — a
 * fabricated 1500 shown as if it were real is exactly what §7.1 set out to end.
 */
export function PlayerStrip({ name, rating, clock, isWhite, fen }: PlayerStripProps) {
  const material = materialFrom(fen);
  const captured = isWhite ? material.capturedByWhite : material.capturedByBlack;
  const advantage = isWhite ? material.advantage : -material.advantage;

  return (
    <div className="player-strip">
      <span className="player-name">{name}</span>
      <span className="player-rating num">{rating === null ? "Unknown" : rating}</span>
      <span className="player-material" aria-label={`Captured material for ${name}`}>
        {ORDER.filter((kind) => captured[kind] > 0).map((kind) => (
          <span key={kind} className="captured">
            <span aria-hidden="true">{SYMBOLS[kind]}</span>
            {captured[kind] > 1 ? <span className="num">{captured[kind]}</span> : null}
          </span>
        ))}
        {advantage > 0 ? <span className="advantage num">+{advantage}</span> : null}
      </span>
      <span className="player-clock num" aria-label={`Clock for ${name}`}>
        {clock === null ? "Unknown" : formatClock(clock)}
      </span>
    </div>
  );
}
