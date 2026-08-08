import { useCallback } from "react";
import { formatClock } from "../review/divergence";
import type { PickerOutcome } from "../review/gameMeta";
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
  //
  // The set is carried on the wrapper as well as the piece: the outline that
  // lifts these off the canvas is light for the dark set and dark for the light
  // one, and only the wrapper is reachable from the stylesheet.
  return (
    <span
      ref={attach}
      className={`captured-icon cg-wrap is-${color}`}
      aria-hidden="true"
    />
  );
}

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

  return (
    <div className="player-strip">
      <span className="player-name">{name}</span>
      <span className="player-rating">{rating === null ? "Unknown" : rating}</span>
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
      >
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
