import type { Candidate } from "../types";

interface RepliesProps {
  candidate: Candidate | null;
  caveat: string | null;
  onPreviewMove: (uci: string | null) => void;
}

const UNIFORM_20_NATS = Math.log(20);

export function Replies({ candidate, caveat, onPreviewMove }: RepliesProps) {
  if (!candidate) {
    return (
      <section className="reply-panel" aria-labelledby="reply-heading">
        <div className="panel-title-row"><h3 id="reply-heading">Modelled replies</h3></div>
        <p className="empty-copy">Select a candidate to inspect its reply distribution.</p>
      </section>
    );
  }

  const maxProbability = candidate.replies.reduce(
    (maximum, reply) => Math.max(maximum, reply.probability),
    0.0001,
  );

  return (
    <section className="reply-panel" aria-labelledby="reply-heading">
      <div className="panel-title-row reply-title">
        <h3 id="reply-heading">Modelled replies after {candidate.san}</h3>
        <span>
          top {(candidate.top_reply_probability * 100).toFixed(1)}% · entropy{" "}
          {candidate.reply_entropy.toFixed(3)} nats
        </span>
      </div>
      {caveat ? <p className="caveat" role="note">{caveat}</p> : null}
      <div className="reply-chart" role="img" aria-label={`Reply probabilities after ${candidate.san}`}>
        {candidate.replies.map((reply) => (
          <button
            key={reply.uci}
            className="reply-row"
            type="button"
            onFocus={() => onPreviewMove(reply.uci)}
            onBlur={() => onPreviewMove(null)}
            onMouseEnter={() => onPreviewMove(reply.uci)}
            onMouseLeave={() => onPreviewMove(null)}
          >
            <span>{reply.san}</span>
            <i aria-hidden="true">
              <b style={{ width: `${(reply.probability / maxProbability) * 100}%` }} />
            </i>
            <strong>{(reply.probability * 100).toFixed(1)}%</strong>
          </button>
        ))}
      </div>
      <p className="method-note">Uniform over 20 replies: {UNIFORM_20_NATS.toFixed(3)} nats.</p>
    </section>
  );
}
