import type { Candidate } from "../types";

interface CandidatesProps {
  candidates: Candidate[];
  selected: string | null;
  onSelect: (uci: string) => void;
  onPreview: (uci: string | null) => void;
}

export function Candidates({ candidates, selected, onSelect, onPreview }: CandidatesProps) {
  return (
    <section className="candidate-panel" aria-labelledby="candidate-heading">
      <div className="panel-title-row">
        <h3 id="candidate-heading">Candidates</h3>
        <span>ordered by practical score</span>
      </div>
      <div className="table-scroll">
        <table className="candidate-table">
          <thead>
            <tr>
              <th scope="col">Move</th>
              <th scope="col">Eval</th>
              <th scope="col">Practical score</th>
              <th scope="col">trap_ev</th>
              <th scope="col">trap_mass</th>
            </tr>
          </thead>
          <tbody>
            {candidates.map((candidate) => (
              <tr
                key={candidate.uci}
                className={candidate.uci === selected ? "is-selected" : undefined}
                aria-selected={candidate.uci === selected}
                tabIndex={0}
                onClick={() => onSelect(candidate.uci)}
                onFocus={() => onPreview(candidate.uci)}
                onBlur={() => onPreview(null)}
                onMouseEnter={() => onPreview(candidate.uci)}
                onMouseLeave={() => onPreview(null)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" || event.key === " ") onSelect(candidate.uci);
                }}
              >
                <td>
                  {candidate.is_engine_top ? (
                    <span className="engine-marker" title="Stockfish's highest evaluation">◆</span>
                  ) : (
                    <span className="engine-marker is-empty" aria-hidden="true">◆</span>
                  )}
                  {candidate.san}
                </td>
                <td>{candidate.mate !== null ? `#${candidate.mate}` : candidate.eval_cp ?? "—"}</td>
                <td>{candidate.practical_score.toFixed(3)}</td>
                <td>{candidate.trap_ev.toFixed(3)}</td>
                <td>{(candidate.trap_mass * 100).toFixed(1)}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="method-note">
        ◆ marks Stockfish's highest evaluation. ADR 010 found no depth-1 ranking advantage;
        ordering differences are observations, not advice.
      </p>
    </section>
  );
}
