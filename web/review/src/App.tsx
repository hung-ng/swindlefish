import { useMemo, useRef, useState } from "react";
import { AccountReport } from "./components/AccountReport";
import { Board } from "./components/Board";
import { GameReport } from "./components/GameReport";
import { MoveList } from "./components/MoveList";
import { PracticalBar } from "./components/PracticalBar";
import { fetchRecentGames as fetchChesscomGames } from "./chesscom/api";
import { EnginePool } from "./engine/stockfish";
import { fetchRecentGames as fetchLichessGames } from "./lichess/api";
import type { ParsedGame } from "./lichess/pgn";
import { practicalScore } from "./model/winprob";
import { reviewGameLazily } from "./review/lazy";
import { accountReport } from "./review/report";
import type { ReviewedGame } from "./review/verdict";

type Phase = "idle" | "fetching" | "picking" | "reviewing" | "done";

/**
 * Where the games come from. The difference that matters is not the API but the
 * data: Lichess ships `%eval` in the PGN, so a review is graded the instant it
 * loads; chess.com ships none, so every position needs a real engine search.
 */
type Site = "lichess" | "chesscom";

/**
 * Which side the named player had. Lichess usernames are case-insensitive, so
 * the comparison is folded; a name matching neither side returns null rather
 * than silently reviewing white's moves as if they were the user's.
 */
export function playerSide(game: ParsedGame, username: string): "white" | "black" | null {
  const wanted = username.trim().toLowerCase();
  if (game.white.toLowerCase() === wanted) return "white";
  if (game.black.toLowerCase() === wanted) return "black";
  return null;
}

export function App() {
  const [username, setUsername] = useState("");
  const [site, setSite] = useState<Site>("lichess");
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [games, setGames] = useState<ParsedGame[]>([]);
  const [reviewed, setReviewed] = useState<ReviewedGame | null>(null);
  const [current, setCurrent] = useState<ParsedGame | null>(null);
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const engine = useRef<EnginePool | null>(null);
  /** Identity of the review currently allowed to update state. */
  const activeRun = useRef<object | null>(null);

  const report = useMemo(() => (reviewed ? accountReport([reviewed]) : null), [reviewed]);

  async function loadGames() {
    setError(null);
    setPhase("fetching");
    try {
      const fetch = site === "lichess" ? fetchLichessGames : fetchChesscomGames;
      // Spawn the engines while the network call is in flight. Each costs ~2s of
      // wasm init before it can answer anything, and that is pure latency if it
      // is first paid after the user has already picked a game.
      engine.current ??= new EnginePool();
      const fetched = await fetch(username, 10);
      setGames(fetched);
      if (fetched.length === 0) {
        setError(`No games with clocks found for "${username}".`);
        setPhase("idle");
        return;
      }
      setPhase("picking");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
      setPhase("idle");
    }
  }

  async function review(game: ParsedGame) {
    const side = playerSide(game, username);
    if (side === null) {
      setError(`"${username}" did not play in that game.`);
      return;
    }

    // Abandon any run still in flight, so switching games does not leave two
    // analyses interleaving updates into the same view.
    const run = {};
    activeRun.current = run;

    setError(null);
    setCurrent(game);
    setReviewed(null);
    setSelectedPly(null);
    setPhase("reviewing");
    setProgress({ done: 0, total: game.positions.length });
    engine.current ??= new EnginePool();

    try {
      await reviewGameLazily({
        game,
        playerIsWhite: side === "white",
        analyser: engine.current,
        // Nothing is pre-seeded on chess.com, so completing the player's own
        // moves first is what makes grades appear at twice the rate.
        playerMovesFirst: site === "chesscom",
        // Spread the searches across the pool. chess.com ships no `%eval`, so
        // every position is searched locally and this is where the wait is.
        concurrency: engine.current.size,
        onUpdate: (review, done, total) => {
          if (activeRun.current !== run) return;
          setReviewed(review);
          setProgress({ done, total });
          // Land on the first graded move as soon as one exists, but never
          // move the board out from under someone who has clicked a move.
          setSelectedPly((current) => current ?? review.positions[0]?.ply ?? null);
        },
        shouldStop: () => activeRun.current !== run,
      });
      if (activeRun.current === run) setPhase("done");
    } catch (cause) {
      if (activeRun.current === run) {
        setError(cause instanceof Error ? cause.message : String(cause));
        setPhase("picking");
      }
    } finally {
      if (activeRun.current === run) setProgress(null);
    }
  }

  const selected = reviewed?.positions.find((p) => p.ply === selectedPly) ?? null;
  const currentPosition = current?.positions.find((p) => p.ply === selectedPly) ?? null;
  const orientation = current ? (playerSide(current, username) ?? "white") : "white";

  /**
   * Whether every move the player made has a grade. The whole-game figures are
   * only honest once this holds — see the note beside them below.
   */
  const isComplete =
    reviewed !== null &&
    current !== null &&
    reviewed.positions.length ===
      current.positions.filter((p) => p.stmIsWhite === (orientation === "white")).length;

  return (
    <main className="app">
      <header>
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
          onChange={(event) => {
            setSite(event.target.value as Site);
            setGames([]);
            setReviewed(null);
            setCurrent(null);
            setPhase("idle");
          }}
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
          here — expect a few minutes per game, with your own moves graded first.
          Lichess games are graded instantly from the evals it ships.
        </p>
      ) : null}

      {error ? <p className="error">{error}</p> : null}

      {phase === "picking" && games.length > 0 ? (
        <ul className="game-picker">
          {games.map((game) => (
            <li key={game.id}>
              <button type="button" onClick={() => void review(game)}>
                {game.white} vs {game.black} — {game.timeControl} — {game.result}
                {/*
                  Only shown for chess.com: a Lichess game is graded instantly
                  from its own evals, so its length costs the reader nothing.
                */}
                {site === "chesscom" ? (
                  <span className="move-narrow">
                    {" "}
                    · {Math.round(game.positions.length / 2)} moves, ≈
                    {Math.max(1, Math.round((game.positions.length * 4) / 60))} min to
                    analyse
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
            ? ", starting from the move you are looking at; narrow badges appear as each position is searched."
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
              <PracticalBar
                practical={practicalScore(selected.input)}
                evalCp={selected.input.evalCp}
                k={selected.graded.k}
                isNarrow={selected.wasNarrowWin}
                candidateCount={selected.graded.candidateCount}
              />
            ) : null}
          </div>
          <div className="side-column">
            {/*
              Both of these summarise the whole game, so they are withheld until
              every one of the player's moves is graded. A Clock Tax over half the
              positions is not a smaller Clock Tax, it is a wrong one — and "you
              resigned a 31% position" is meaningless before the final ply exists.

              For a game Lichess has analysed this is true on the first render,
              because the PGN evals seed every position; only an un-analysed game
              has to wait for the engine.
            */}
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
