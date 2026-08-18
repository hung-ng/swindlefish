import { useEffect, useLayoutEffect, useRef, type KeyboardEvent } from "react";
import type { PromotionPiece } from "../useScratchAnalysis";

const PIECES: Array<{ piece: PromotionPiece; name: string; role: string }> = [
  { piece: "q", name: "queen", role: "queen" },
  { piece: "r", name: "rook", role: "rook" },
  { piece: "b", name: "bishop", role: "bishop" },
  { piece: "n", name: "knight", role: "knight" },
];

function ChessgroundPiece({ role, color }: { role: string; color: "white" | "black" }) {
  const host = useRef<HTMLSpanElement>(null);

  // Chessground intentionally renders custom <piece> elements. Creating that
  // leaf imperatively keeps its real piece theme without asking React to treat
  // the custom element as a component.
  useLayoutEffect(() => {
    const piece = document.createElement("piece");
    piece.className = `${role} ${color}`;
    host.current?.replaceChildren(piece);
    return () => piece.remove();
  }, [color, role]);

  return <span ref={host} className="promotion-piece" aria-hidden="true" />;
}

export function PromotionChooser({
  request,
  color,
  onChoose,
  onCancel,
}: {
  request: { from: string; to: string };
  color: "white" | "black";
  onChoose(piece: PromotionPiece): void;
  onCancel(): void;
}) {
  const dialog = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    opener.current = document.activeElement as HTMLElement | null;
    dialog.current?.querySelector<HTMLButtonElement>("button")?.focus();
    return () => opener.current?.focus();
  }, []);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      event.preventDefault();
      onCancel();
      return;
    }
    if (event.key !== "Tab") return;
    const buttons = [...(dialog.current?.querySelectorAll<HTMLButtonElement>("button") ?? [])];
    if (buttons.length === 0) return;
    const current = buttons.indexOf(document.activeElement as HTMLButtonElement);
    const next = event.shiftKey
      ? (current - 1 + buttons.length) % buttons.length
      : (current + 1) % buttons.length;
    event.preventDefault();
    buttons[next].focus();
  };

  return (
    <div className="promotion-backdrop">
      <div
        ref={dialog}
        className="promotion-chooser cg-wrap"
        role="dialog"
        aria-modal="true"
        aria-label={`Choose promotion for ${request.from} to ${request.to}`}
        onKeyDown={onKeyDown}
      >
        <p>Promote pawn to</p>
        <div className="promotion-options">
          {PIECES.map(({ piece, name, role }) => (
            <button
              key={piece}
              type="button"
              aria-label={`Promote to ${name}`}
              onClick={() => onChoose(piece)}
            >
              <ChessgroundPiece role={role} color={color} />
              <span>{name}</span>
            </button>
          ))}
        </div>
        <button type="button" className="promotion-cancel" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </div>
  );
}
