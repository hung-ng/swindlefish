import { Board, practicalScore } from "@swindlefish/shared";
import { estimateSeconds, formatEstimate } from "./engine/estimate";
import { defaultPoolPlan } from "./engine/stockfish";
import { AccountReport } from "./components/AccountReport";
import { DivergenceBar } from "./components/DivergenceBar";
import { GameReport } from "./components/GameReport";
import { MoveList } from "./components/MoveList";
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
    selectedPly,
    setSelectedPly,
    progress,
    report,
    isComplete,
    orientation,
    loadGames,
    review,
  } = useReview();

  // The same plan `EnginePool` will build, so the estimate reflects the machine
  // actually doing the work rather than a fixed worst case.
  const poolPlan = defaultPoolPlan();

  const selected = reviewed?.positions.find((position) => position.ply === selectedPly) ?? null;
  const currentPosition =
    current?.positions.find((position) => position.ply === selectedPly) ?? null;

  return (
    <main className="app">
      <header className="masthead">
        <h1>Practical Review</h1>
        <p className="tagline">
          What your positions were worth for these two players on these clocks.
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

      {site === "chesscom" ? (
        <p className="method-note">
          chess.com does not publish evaluations, so every position has to be searched
          here, with your own moves graded first — each game below shows what that
          costs on this machine. Lichess games are graded instantly from the evals it
          ships.
        </p>
      ) : null}

      {error ? <p className="error">{error}</p> : null}

      {phase === "picking" && games.length > 0 ? (
        <ul className="game-picker">
          {games.map((game) => (
            <li key={game.id}>
              <button type="button" onClick={() => void review(game)}>
                <span className="game-players">
                  {game.white} vs {game.black}
                </span>
                <span className="game-meta num">
                  {game.timeControl} · {game.result}
                </span>
                {site === "chesscom" ? (
                  <span className="game-cost num">
                    {Math.round(game.positions.length / 2)} moves,{" "}
                    {formatEstimate(estimateSeconds(game.positions.length, poolPlan))}
                  </span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      {phase === "reviewing" ? (
        <p className="status">
          {site === "lichess"
            ? "Grades below come from Lichess's own evaluations. Refining them"
            : "Searching every position, your own moves first. Analysing"}{" "}
          at depth 12 with twenty candidates
          {progress ? ` — ${progress.done} of ${progress.total}` : ""}
          {site === "lichess"
            ? ", starting from the move you are looking at."
            : "; moves appear as each pair completes."}
        </p>
      ) : null}

      {reviewed && report ? (
        <div className="review">
          <div className="board-column">
            {currentPosition ? (
              <Board fen={currentPosition.fen} orientation={orientation} />
            ) : null}
            {selected ? (
              <DivergenceBar
                input={selected.input}
                practical={practicalScore(selected.input)}
              />
            ) : null}
          </div>
          <div className="side-column">
            {isComplete ? (
              <>
                <AccountReport report={report} />
                <GameReport game={reviewed} />
              </>
            ) : (
              <p className="method-note">
                Clock Tax and the game summary cover the whole game, so they appear
                once every move has been graded.
              </p>
            )}
            <MoveList
              positions={reviewed.positions}
              selectedPly={selectedPly}
              onSelect={setSelectedPly}
            />
          </div>
        </div>
      ) : null}
    </main>
  );
}
