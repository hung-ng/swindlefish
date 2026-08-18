import { useRef } from "react";
import { LABEL_COPY } from "../review/classification";
import { pairScratchMoves, type ScratchMove } from "../review/scratchLine";

function ScratchMoveCell({
  move,
  index,
  selectedIndex,
  onSelect,
  onRetry,
}: {
  move: ScratchMove | undefined;
  index: number | undefined;
  selectedIndex: number | null;
  onSelect(index: number): void;
  onRetry(index: number): void;
}) {
  const moveButtonRef = useRef<HTMLButtonElement>(null);
  if (!move || index === undefined) return <td className="move-cell" />;
  const ready = move.evaluation.status === "ready" ? move.evaluation.evaluation : null;
  const classification = ready?.classification ?? null;
  const symbol = classification?.symbol ?? null;
  const pending = move.evaluation.status === "queued" || move.evaluation.status === "analyzing";
  const failed = move.evaluation.status === "failed";

  return (
    <td className="move-cell scratch-move-cell">
      <button
        ref={moveButtonRef}
        type="button"
        className={`move-cell-button is-scratch${selectedIndex === index ? " is-selected" : ""}`}
        aria-current={selectedIndex === index ? "true" : undefined}
        onClick={() => onSelect(index)}
      >
        <span className="move-san">{move.san}</span>
        {classification && symbol ? (
          <span
            className={`move-classification is-${classification.label}`}
            aria-label={`${LABEL_COPY[classification.label].name}, ${classification.pointsLost} practical points lost`}
          >
            <span aria-hidden="true">{symbol}</span>
          </span>
        ) : null}
        {pending ? (
          <span className="move-classification is-pending" aria-label="Analysis pending">
            <span aria-hidden="true">…</span>
          </span>
        ) : null}
        {failed ? (
          <span className="move-classification is-failed" aria-hidden="true">!</span>
        ) : null}
      </button>
      {failed ? (
        <button
          type="button"
          className="scratch-retry"
          onClick={() => {
            onRetry(index);
            queueMicrotask(() => moveButtonRef.current?.focus());
          }}
        >
          Retry analysis
        </button>
      ) : null}
    </td>
  );
}

export function ScratchMoveTable({
  originLabel,
  moves,
  selectedIndex,
  onSelect,
  onRetry,
}: {
  originLabel: string;
  moves: ScratchMove[];
  selectedIndex: number | null;
  onSelect(index: number): void;
  onRetry(index: number): void;
}) {
  if (moves.length === 0) return null;
  const indexById = new Map(moves.map((move, index) => [move.id, index]));
  const rows = pairScratchMoves(moves);

  return (
    <section className="scratch-score" aria-label="Temporary exploration">
      <header className="scratch-score-header">
        <span>
          <strong>Exploration</strong>
          <span className="visually-hidden"> from {originLabel}</span>
        </span>
      </header>
      <table className="move-table scratch-move-table">
        <caption className="visually-hidden">Temporary exploration score</caption>
        <tbody>
          {rows.map((row) => (
            <tr key={row.number}>
              <th scope="row" className="move-number num">{row.number}.</th>
              <ScratchMoveCell
                move={row.white}
                index={row.white ? indexById.get(row.white.id) : undefined}
                selectedIndex={selectedIndex}
                onSelect={onSelect}
                onRetry={onRetry}
              />
              <ScratchMoveCell
                move={row.black}
                index={row.black ? indexById.get(row.black.id) : undefined}
                selectedIndex={selectedIndex}
                onSelect={onSelect}
                onRetry={onRetry}
              />
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
