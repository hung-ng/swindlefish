import { ReviewWorkspace } from "./components/ReviewWorkspace";
import {
  formatGameResult,
  formatTimeControl,
  pickerOutcome,
} from "./review/gameMeta";
import { useReview } from "./useReview";

export { playerSide } from "./playerSide";

export function App() {
  const {
    username,
    setUsername,
    site,
    setSite,
    phase,
    error,
    games,
    reviewed,
    current,
    progress,
    report,
    isComplete,
    orientation,
    loadGames,
    review,
    page,
    setPage,
    pageCount,
    pageGames,
    fetchMore,
    isFetchingMore,
    lastFetchedAt,
    backToPicker,
  } = useReview();

  // Once a game is picked the masthead and import form collapse into the
  // toolbar, which is what frees the vertical space the board needs (018 §4.1).
  //
  // `backToPicker` returns to the list the user came from, clearing reviewed
  // state without discarding the fetched games (018 §5.3 covers the former, not
  // the latter).
  if (current && (phase === "reviewing" || phase === "done")) {
    return (
      <ReviewWorkspace
        game={current}
        reviewed={reviewed}
        report={report}
        orientation={orientation}
        isComplete={isComplete}
        progress={progress}
        site={site}
        onBack={backToPicker}
      />
    );
  }

  return (
    <main className="app">
      <header className="masthead">
        <h1>
          Swindlefish
          <span className="masthead-tool">Practical Review</span>
        </h1>
        <p className="tagline">
          Your games re-graded for the players and clocks that were actually there.
        </p>
      </header>

      <section className="entry">
        <label htmlFor="site">Site</label>
        <select
          id="site"
          value={site}
          onChange={(event) => setSite(event.target.value as "lichess" | "chesscom")}
        >
          <option value="lichess">Lichess</option>
          <option value="chesscom">chess.com</option>
        </select>
        <label htmlFor="username">Username</label>
        <input
          id="username"
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && username) void loadGames();
          }}
        />
        <button type="button" onClick={() => void loadGames()} disabled={!username}>
          {phase === "fetching" ? "Fetching…" : "Fetch games"}
        </button>
      </section>

      {error ? <p className="error">{error}</p> : null}

      {phase === "picking" && games.length > 0 ? (
        <>
          <ul className="game-picker">
            {pageGames.map((game) => {
              const playerIsWhite =
                game.white.toLowerCase() === username.trim().toLowerCase();
              const outcome = pickerOutcome({
                ending: game.ending,
                result: game.result,
                playerIsWhite,
              });

              return (
                <li key={game.id} className={`game-picker-row is-${outcome.kind}`}>
                  <button type="button" onClick={() => void review(game)}>
                    <span className="game-players">
                      {game.white} vs {game.black}
                    </span>
                    <span className={`game-outcome is-${outcome.kind}`}>
                      <span>{outcome.label}</span>
                    </span>
                    <span className="game-method">
                      {outcome.method ?? ""}
                    </span>
                    <span className="game-time num">
                      {formatTimeControl(game.timeControl)}
                    </span>
                    <span className="game-result num">
                      {formatGameResult(game.result)}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>

          <nav className="picker-footer" aria-label="Game list pages">
            <button
              type="button"
              onClick={() => setPage(page - 1)}
              disabled={page === 0}
            >
              Previous
            </button>
            <span className="num">
              Page {page + 1} of {pageCount}
            </span>
            <button
              type="button"
              onClick={() => setPage(page + 1)}
              disabled={page >= pageCount - 1}
            >
              Next
            </button>

            {page >= pageCount - 1 ? (
              <button
                type="button"
                onClick={() => void fetchMore()}
                disabled={isFetchingMore}
              >
                {isFetchingMore ? "Fetching…" : "Fetch more games"}
              </button>
            ) : null}

            {lastFetchedAt ? (
              <span className="picker-freshness">
                Updated {new Date(lastFetchedAt).toLocaleTimeString()}
                <button type="button" onClick={() => void loadGames()}>
                  Refresh
                </button>
              </span>
            ) : null}
          </nav>
        </>
      ) : null}

      {/*
        Analysis progress is reported by the workspace's own toolbar now: once a
        game is picked this component has already returned above, so a status
        line here would be unreachable.
      */}
    </main>
  );
}
