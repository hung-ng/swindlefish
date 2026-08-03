import { useMemo, useState } from "react";
import { api } from "../api";
import type { GameSummary } from "../types";

interface ImportViewProps {
  onOpenGame: (gameId: string) => void;
}

export function ImportView({ onOpenGame }: ImportViewProps) {
  const [source, setSource] = useState("lichess");
  const [username, setUsername] = useState("");
  const [games, setGames] = useState<GameSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [scrambleOnly, setScrambleOnly] = useState(false);
  const [savedOnly, setSavedOnly] = useState(false);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const result = await api.importGames(source, username.trim(), 30);
      setGames(result.games);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    } finally {
      setLoading(false);
    }
  }

  const evalsAvailable = games.length === 0 || games[0].source_carries_evals;
  const shown = useMemo(
    () =>
      games.filter(
        (game) =>
          (!scrambleOnly || game.entered_scramble) &&
          (!savedOnly || game.was_losing_and_saved === true),
      ),
    [games, savedOnly, scrambleOnly],
  );

  return (
    <section className="landing-view" aria-labelledby="import-heading">
      <header className="view-heading">
        <div>
          <h2 id="import-heading">Import games</h2>
          <p>Fetch a recent archive, shortlist it from PGN annotations, then inspect any ply.</p>
        </div>
        <span className="count-readout">{shown.length.toString().padStart(2, "0")} shown</span>
      </header>

      <form
        className="import-form"
        onSubmit={(event) => {
          event.preventDefault();
          void load();
        }}
      >
        <label>
          Source
          <select value={source} onChange={(event) => setSource(event.target.value)}>
            <option value="lichess">Lichess</option>
            <option value="chess.com">chess.com</option>
          </select>
        </label>
        <label className="username-field">
          Username
          <input
            value={username}
            placeholder="player handle"
            autoComplete="off"
            onChange={(event) => setUsername(event.target.value)}
          />
        </label>
        <button className="primary-button" type="submit" disabled={loading || !username.trim()}>
          {loading ? "Fetching…" : "Fetch games"}
        </button>
      </form>

      <div className="filter-rail" aria-label="Game filters">
        <label>
          <input
            type="checkbox"
            checked={scrambleOnly}
            onChange={(event) => setScrambleOnly(event.target.checked)}
          />
          Entered a time scramble
        </label>
        <label title={evalsAvailable ? undefined : "This source carries no evaluations"}>
          <input
            type="checkbox"
            checked={savedOnly}
            disabled={!evalsAvailable}
            onChange={(event) => setSavedOnly(event.target.checked)}
          />
          Was losing and did not lose
          {!evalsAvailable ? <em> — unavailable for this source</em> : null}
        </label>
      </div>

      {error ? <p className="error-message" role="alert">{error}</p> : null}

      <div className="game-list" aria-live="polite">
        {shown.map((game) => (
          <button
            className="game-row"
            key={game.game_id}
            type="button"
            onClick={() => onOpenGame(game.game_id)}
          >
            <span className="game-players">
              <strong>{game.white}</strong>
              <span>{game.white_rating ?? "?"}</span>
              <i>vs</i>
              <strong>{game.black}</strong>
              <span>{game.black_rating ?? "?"}</span>
            </span>
            <span>{game.result}</span>
            <span>{game.time_control}</span>
            <span>{game.entered_scramble ? "scramble" : "comfortable"}</span>
            <span className="row-arrow" aria-hidden="true">→</span>
          </button>
        ))}
        {!loading && games.length === 0 ? (
          <div className="empty-state">
            <span>Archive idle</span>
            <p>Enter a username to load inspectable games.</p>
          </div>
        ) : null}
      </div>
    </section>
  );
}
