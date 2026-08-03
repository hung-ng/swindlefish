import { gameVerdicts, type ReviewedGame } from "../review/verdict";

export function GameReport({ game }: { game: ReviewedGame }) {
  const verdicts = gameVerdicts(game);
  if (verdicts.length === 0) return null;

  return (
    <section className="game-report" aria-label="Game findings">
      <h3>What happened</h3>
      <ul>
        {verdicts.map((verdict) => (
          <li key={verdict}>{verdict}</li>
        ))}
      </ul>
    </section>
  );
}
