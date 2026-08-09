import { useEffect, useRef } from "react";
import type { MoveFrame } from "../review/timeline";

/** One decimal throughout: "12.0s" under a minute, "1:35.0" above it. */
export function formatSpent(seconds: number | null): string | null {
  if (seconds === null) return null;
  const tenths = Math.round(seconds * 10);
  const minutes = Math.floor(tenths / 600);
  const secondsWithinMinute = Math.floor((tenths % 600) / 10);
  const decimal = tenths % 10;
  if (minutes === 0) return `${secondsWithinMinute}.${decimal}s`;
  return `${minutes}:${String(secondsWithinMinute).padStart(2, "0")}.${decimal}`;
}

interface MoveTableProps {
  frames: MoveFrame[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
  locked?: boolean;
}

/** One move's cell: SAN plus whatever is honestly known about it. */
function MoveCell({
  frame,
  isSelected,
  onSelect,
  locked,
}: {
  frame: MoveFrame | undefined;
  isSelected: boolean;
  onSelect: (ply: number) => void;
  locked: boolean;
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
  const spent = formatSpent(frame.secondsSpent);
  const thrown = frame.label === "decisive" && frame.cost !== null;
  const narrow =
    frame.narrowness === "known" &&
    frame.wasNarrowWin &&
    frame.k !== null &&
    frame.candidateCount !== null;

  return (
    <td className="move-cell">
      <button
        ref={ref}
        type="button"
        className={className}
        aria-current={isSelected ? "true" : undefined}
        disabled={locked}
        onClick={() => onSelect(frame.ply)}
      >
        <span className="move-san">{frame.san}</span>
        {spent ? <span className="move-spent num">{spent}</span> : null}
        {narrow || thrown ? (
          <span className="move-markers">
            {narrow ? (
              <span
                className="move-marker is-narrow"
                aria-label={`Narrow: ${frame.k} of ${frame.candidateCount} moves held the win`}
                title="Narrow winning position"
              >
                ▲
              </span>
            ) : null}
            {thrown ? (
              <span
                className="move-marker is-thrown"
                aria-label={`Threw ${Math.round(frame.cost! * 100)} practical points`}
                title="Decisive practical loss"
              >
                ▼
              </span>
            ) : null}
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
export function MoveTable({
  frames,
  selectedPly,
  onSelect,
  locked = false,
}: MoveTableProps) {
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
    <div className="move-table-scroll" aria-disabled={locked || undefined}>
      <table className={locked ? "move-table is-locked" : "move-table"}>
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
                locked={locked}
              />
              <MoveCell
                frame={row.black}
                isSelected={row.black?.ply === selectedPly}
                onSelect={onSelect}
                locked={locked}
              />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
