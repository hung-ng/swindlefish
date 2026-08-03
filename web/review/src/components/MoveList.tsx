import type { ReviewedPosition } from "../review/verdict";

interface MoveListProps {
  positions: ReviewedPosition[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
}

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
            {position.graded.narrowNote ? (
              <span className="move-narrow">{position.graded.narrowNote}</span>
            ) : null}
          </button>
        </li>
      ))}
    </ol>
  );
}
