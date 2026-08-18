import { LABEL_COPY } from "../review/classification";
import { momentMoveName, type ReviewMoment } from "../review/moments";

export function MomentsPanel({
  moments,
  onSelect,
  locked = false,
}: {
  moments: ReviewMoment[];
  onSelect(ply: number): void;
  locked?: boolean;
}) {
  if (moments.length === 0) {
    return <p className="moments-empty">No major turning points in this game.</p>;
  }

  return (
    <ol className="moments-list" aria-label="Important game moments">
      {moments.map((moment) => {
        const label = LABEL_COPY[moment.classification.label].name;
        const points = moment.classification.pointsLost;
        const accessible = [
          momentMoveName(moment),
          label,
          points > 0 ? `${points} practical points lost` : "no practical points lost",
          moment.evidence,
        ].join(", ");
        return (
          <li key={moment.ply}>
            <button
              type="button"
              aria-label={accessible}
              disabled={locked}
              onClick={() => onSelect(moment.ply)}
            >
              <span className="moment-heading">
                <span className="moment-move num">{momentMoveName(moment)}</span>
                <span className={`move-classification is-${moment.classification.label}`}>
                  <span aria-hidden="true">{moment.classification.symbol}</span> {label}
                </span>
              </span>
              <span className="moment-evidence">{moment.evidence}</span>
              {points > 0 ? (
                <span className="moment-cost num">−{points} practical pts</span>
              ) : null}
              <span className="moment-action">Inspect position</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}
