import { formatClock } from "../review/divergence";
import type { PickerOutcome } from "../review/gameMeta";
import { materialFrom, type PieceKind } from "../review/material";
import { CapturedPieceGlyph } from "./CapturedPieceGlyph";

const PIECE_NAMES: Record<PieceKind, string> = {
  q: "queen",
  r: "rook",
  b: "bishop",
  n: "knight",
  p: "pawn",
};

const ORDER: PieceKind[] = ["q", "r", "b", "n", "p"];

/** "2 pawns, 1 knight" — the icons are decorative, so the label carries them. */
function describeCaptured(
  captured: Record<PieceKind, number>,
  advantage: number,
): string {
  const parts = ORDER.filter((kind) => captured[kind] > 0).map((kind) => {
    const count = captured[kind];
    return `${count} ${PIECE_NAMES[kind]}${count > 1 ? "s" : ""}`;
  });
  if (parts.length === 0) return "No captures";
  const ahead = advantage > 0 ? `; ahead by ${advantage}` : "";
  return `Captured: ${parts.join(", ")}${ahead}`;
}

interface PlayerStripProps {
  name: string;
  /** Null when the source published no rating — rendered "Unknown", never 1500. */
  rating: number | null;
  /** Null when the source published no clock for this state. */
  clock: number | null;
  isWhite: boolean;
  /** The displayed position, which is what captured material is read from. */
  fen: string;
  /**
   * The outcome at the final position, else null. Carries the method — Checkmate,
   * Resignation, Time — so the board view states how the game ended rather than
   * only that it did.
   */
  resultChip?: PickerOutcome | null;
}

/**
 * Identity, rating, captured material, and clock for one player.
 *
 * Unknown source metadata renders as "Unknown" (018 §4.2). The model's internal
 * fallbacks live in `toModelInput` and must never reach this component — a
 * fabricated 1500 shown as if it were real is exactly what §7.1 set out to end.
 */
export function PlayerStrip({
  name,
  rating,
  clock,
  isWhite,
  fen,
  resultChip = null,
}: PlayerStripProps) {
  const material = materialFrom(fen);
  const captured = isWhite ? material.capturedByWhite : material.capturedByBlack;
  const advantage = isWhite ? material.advantage : -material.advantage;
  const capturedColor = isWhite ? "black" : "white";
  const hasMaterial = ORDER.some((kind) => captured[kind] > 0);

  return (
    <div className={`player-strip${hasMaterial ? " has-material" : ""}`}>
      <span className="player-identity">
        <span className="player-name">{name}</span>
        <span className="player-rating">{rating === null ? "Unknown" : rating}</span>
      </span>
      {resultChip ? (
        <span className={`player-result is-${resultChip.kind}`}>
          {resultChip.label}
          {resultChip.method ? (
            <span className="player-result-method"> · {resultChip.method}</span>
          ) : null}
        </span>
      ) : null}
      <span
        className="player-material"
        aria-label={`${name}. ${describeCaptured(captured, advantage)}`}
        hidden={!hasMaterial}
      >
        {ORDER.filter((kind) => captured[kind] > 0).map((kind) => (
          <span
            key={kind}
            className={`captured captured-group is-${PIECE_NAMES[kind]}`}
          >
            {Array.from({ length: captured[kind] }, (_, index) => (
              <CapturedPieceGlyph
                key={`${kind}-${index}`}
                kind={kind}
                color={capturedColor}
              />
            ))}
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
