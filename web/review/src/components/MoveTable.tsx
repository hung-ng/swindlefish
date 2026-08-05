import { useEffect, useRef } from "react";
import type { MoveFrame } from "../review/timeline";

interface MoveTableProps {
  frames: MoveFrame[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
}

/** One move's cell: SAN plus whatever is honestly known about it. */
function MoveCell({
  frame,
  isSelected,
  onSelect,
}: {
  frame: MoveFrame | undefined;
  isSelected: boolean;
  onSelect: (ply: number) => void;
}) {
  const ref = useRef<HTMLButtonElement>(null);

  // Keep the selected row reachable while autoplay or a shortcut moves it.
  // Feature-detected: jsdom has no `scrollIntoView`, and scrolling is a nicety
  // here rather than something worth throwing a render over.
  useEffect(() => {
    if (!isSelected) return;
    ref.current?.scrollIntoView?.({ block: "nearest" });
  }, [isSelected]);

  if (!frame) return <td className="move-cell" />;

  const className = [
    "move-cell-button",
    frame.isReviewedPlayer ? "is-reviewed" : "is-opponent",
    isSelected ? "is-selected" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <td className="move-cell">
      <button
        ref={ref}
        type="button"
        className={className}
        aria-current={isSelected ? "true" : undefined}
        onClick={() => onSelect(frame.ply)}
      >
        <span className="move-san">{frame.san}</span>
        {frame.label !== null ? (
          <>
            <span className={`move-label ${frame.label}`}>{frame.label}</span>
            <span className="move-cost num">−{Math.round((frame.cost ?? 0) * 100)}</span>
          </>
        ) : (
          <span className="move-pending">analysing…</span>
        )}
        {/*
          Narrowness is reviewed-player-only and its absence on an opponent move
          is permanent, not pending (018 §5.1) — so an "inapplicable" frame
          renders nothing at all rather than a waiting state.

          Gated on `wasNarrowWin`, not on `k` alone: `k` counts moves above the
          hold threshold, which is 0 in any position nobody is winning, so a bare
          `k <= NARROW_MAX_K` badges every quiet move "narrow 0/20".
        */}
        {frame.narrowness === "known" && frame.wasNarrowWin && frame.k !== null ? (
          <span className="move-narrow">
            <span aria-hidden="true">▲</span> narrow {frame.k}/{frame.candidateCount}
          </span>
        ) : null}
      </button>
    </td>
  );
}

/**
 * The complete game score, two columns, every ply present.
 *
 * Both players' moves are graded, but reviewed-player and opponent rows stay
 * visually distinguishable so the score still reads as one player's review
 * (018 §5.1). Rows never reorder as grades arrive — that is what keeps the
 * workspace from resizing during analysis.
 */
export function MoveTable({ frames, selectedPly, onSelect }: MoveTableProps) {
  const rows: Array<{ number: number; white?: MoveFrame; black?: MoveFrame }> = [];
  for (const frame of frames) {
    const moveNumber = Math.ceil(frame.ply / 2);
    let row = rows[rows.length - 1];
    if (!row || row.number !== moveNumber) {
      row = { number: moveNumber };
      rows.push(row);
    }
    if (frame.moverIsWhite) row.white = frame;
    else row.black = frame;
  }

  return (
    <div className="move-table-scroll">
      <table className="move-table">
        <caption className="visually-hidden">Game score with practical grades</caption>
        <tbody>
          {rows.map((row) => (
            <tr key={row.number}>
              <th scope="row" className="move-number num">
                {row.number}.
              </th>
              <MoveCell
                frame={row.white}
                isSelected={row.white?.ply === selectedPly}
                onSelect={onSelect}
              />
              <MoveCell
                frame={row.black}
                isSelected={row.black?.ply === selectedPly}
                onSelect={onSelect}
              />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
