import { useCallback } from "react";
import { formatClock } from "../review/divergence";
import { materialFrom, type PieceKind } from "../review/material";

const PIECE_NAMES: Record<PieceKind, string> = {
  q: "queen",
  r: "rook",
  b: "bishop",
  n: "knight",
  p: "pawn",
};

const ORDER: PieceKind[] = ["q", "r", "b", "n", "p"];

function CapturedPieceIcon({
  kind,
  color,
}: {
  kind: PieceKind;
  color: "white" | "black";
}) {
  const attach = useCallback(
    (container: HTMLSpanElement | null) => {
      if (container === null) return;
      const piece = document.createElement("piece");
      piece.className = `${PIECE_NAMES[kind]} ${color}`;
      container.replaceChildren(piece);
    },
    [color, kind],
  );

  // Chessground's artwork is keyed to its custom <piece> element. Insert that
  // element outside React's tree so React does not warn about an unknown HTML
  // tag while the icon still uses the exact same embedded SVG as the board.
  return <span ref={attach} className="captured-icon cg-wrap" aria-hidden="true" />;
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
  /** "Won" / "Lost" / "Draw" at the final position, else null. */
  resultChip?: string | null;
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

  return (
    <div className="player-strip">
      <span className="player-name">{name}</span>
      <span className="player-rating num">{rating === null ? "Unknown" : rating}</span>
      {resultChip ? <span className="player-result">{resultChip}</span> : null}
      <span className="player-material" aria-label={`Captured material for ${name}`}>
        {ORDER.filter((kind) => captured[kind] > 0).map((kind) => (
          <span key={kind} className="captured">
            <CapturedPieceIcon kind={kind} color={capturedColor} />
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
