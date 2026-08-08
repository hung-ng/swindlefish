import { ClockSparkline } from "./components/ClockSparkline";
import { PickerFooter } from "./components/PickerFooter";
import { ReviewWorkspace } from "./components/ReviewWorkspace";
import { clockTrace, formatLowClock } from "./review/clockTrace";
import { formatPlayedAt, formatTimeControl, pickerOutcome } from "./review/gameMeta";
import { FETCH_MORE_STEP, useReview } from "./useReview";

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

  const now = Date.now();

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
          autoComplete="username"
          autoCorrect="off"
          autoCapitalize="none"
          spellCheck={false}
          placeholder="your-username…"
          onChange={(event) => setUsername(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && username) void loadGames();
          }}
        />
        <button type="button" onClick={() => void loadGames()} disabled={!username}>
          {phase === "fetching" ? "Fetching…" : "Fetch games"}
        </button>
      </section>

      {/*
        Always mounted, so an error arriving after the fetch is announced rather
        than appearing silently — a live region added at the same moment as its
        text is not reliably read. Empty, it collapses and occupies nothing.
      */}
      <p className="error" role="status" aria-live="polite" hidden={!error}>
        {error ?? ""}
      </p>

      {phase === "picking" && games.length === 0 ? (
        <p className="status">
          No games found for that account. Check the spelling, or try the other
          site.
        </p>
      ) : null}

      {phase === "picking" && games.length > 0 ? (
        <>
          {/*
            One reading for the whole list, so two rows cannot disagree about
            which is more recent, and the relative phrases stay consistent
            within a single render.
          */}
          <ul className="game-picker">
            {pageGames.map((game) => {
              const playerIsWhite =
                game.white.toLowerCase() === username.trim().toLowerCase();
              const outcome = pickerOutcome({
                ending: game.ending,
                result: game.result,
                playerIsWhite,
              });

              const opponent = playerIsWhite ? game.black : game.white;
              const opponentRating = playerIsWhite
                ? game.blackRating
                : game.whiteRating;
              const trace = clockTrace(game, playerIsWhite);
              const played = formatPlayedAt(game.playedAt, now);

              return (
                <li key={game.id} className={`game-picker-row is-${outcome.kind}`}>
                  <button type="button" onClick={() => void review(game)}>
                    <span className="game-players">
                      {/* Which side you had, so the reader does not re-derive it
                          from the name order on every row. The dot is decorative;
                          the side is named in text for anyone not seeing it. */}
                      <span
                        className={`game-side is-${playerIsWhite ? "white" : "black"}`}
                        aria-hidden="true"
                      />
                      <span className="visually-hidden">
                        {playerIsWhite ? "As White," : "As Black,"}
                      </span>
                      <span className="game-opponent">vs {opponent}</span>
                      {opponentRating !== null ? (
                        <span className="game-opponent-rating num">
                          {opponentRating}
                        </span>
                      ) : null}
                    </span>
                    <span className={`game-outcome is-${outcome.kind}`}>
                      <span>{outcome.label}</span>
                      {outcome.method ? (
                        <span className="game-method"> · {outcome.method}</span>
                      ) : null}
                    </span>
                    <span className="game-time num">
                      {formatTimeControl(game.timeControl)}
                    </span>
                    {/* Absent, not zero, when the export carried no %clk tags. */}
                    <span className="game-clock-trace">
                      {trace ? (
                        <>
                          <ClockSparkline trace={trace} />
                          <span
                            className="game-clock-low num"
                            aria-label={`Lowest clock reached: ${formatLowClock(trace.low)}`}
                          >
                            low {formatLowClock(trace.low)}
                          </span>
                        </>
                      ) : null}
                    </span>
                    <span className="game-played">{played ?? ""}</span>
                  </button>
                </li>
              );
            })}
          </ul>

          <PickerFooter
            page={page}
            pageCount={pageCount}
            fetchStep={FETCH_MORE_STEP}
            isFetchingMore={isFetchingMore}
            lastFetchedAt={lastFetchedAt}
            onPrevious={() => setPage(page - 1)}
            onNext={() => setPage(page + 1)}
            onFetchMore={() => void fetchMore()}
            onRefresh={() => void loadGames()}
          />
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
