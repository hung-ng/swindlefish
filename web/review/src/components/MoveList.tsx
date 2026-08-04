import type { ReviewedPosition } from "../review/verdict";

interface MoveListProps {
  positions: ReviewedPosition[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
}

/** The only position-level surface where narrowness (k) appears. */
export function MoveList({ positions, selectedPly, onSelect }: MoveListProps) {
  return (
    <ol className="move-list" aria-label="Reviewed moves">
      {positions.map((position) => (
        <li key={position.ply}>
          <button
            type="button"
            className={position.ply === selectedPly ? "move selected" : "move"}
            onClick={() => onSelect(position.ply)}
          >
            <span className="move-ply">{position.ply}</span>
            <span className={`move-label ${position.graded.label}`}>
              {position.graded.label}
            </span>
            <span className="move-cost">−{(position.graded.cost * 100).toFixed(0)}</span>
            {position.graded.narrowNote && position.graded.k !== null ? (
              <span className="move-narrow" title={position.graded.narrowNote}>
                <span aria-hidden="true">▲</span> narrow {position.graded.k}/
                {position.graded.candidateCount}
              </span>
            ) : null}
          </button>
        </li>
      ))}
    </ol>
  );
}
