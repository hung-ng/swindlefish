import { useMemo, useRef, useState } from "react";
import { fetchRecentGames as fetchChesscomGames } from "./chesscom/api";
import { SwappableCacheStore } from "./engine/cacheStore";
import { openCacheStore } from "./engine/idbCacheStore";
import { EnginePool } from "./engine/stockfish";
import { fetchRecentGames as fetchLichessGames } from "./lichess/api";
import type { ParsedGame } from "./lichess/pgn";
import { playerSide } from "./playerSide";
import { isReviewComplete } from "./review/completion";
import { reviewGameLazily } from "./review/lazy";
import { accountReport } from "./review/report";
import type { ReviewedGame } from "./review/verdict";

export type Phase = "idle" | "fetching" | "picking" | "reviewing" | "done";

/**
 * Where games come from. Lichess includes evaluations in analysed PGNs;
 * chess.com includes none, so every position needs a local engine search.
 */
export type Site = "lichess" | "chesscom";

export function useReview() {
  const [username, setUsername] = useState("");
  const [site, setSiteState] = useState<Site>("lichess");
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [games, setGames] = useState<ParsedGame[]>([]);
  const [reviewed, setReviewed] = useState<ReviewedGame | null>(null);
  const [current, setCurrent] = useState<ParsedGame | null>(null);
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number } | null>(null);
  const engine = useRef<EnginePool | null>(null);
  /**
   * One store for the session, opened once and shared by every pool.
   *
   * Held in a ref rather than created per pool so that switching sites cannot
   * open a second connection to the same database and block on the version.
   */
  const store = useRef<SwappableCacheStore | null>(null);
  /** Identity of the review currently allowed to update state. */
  const activeRun = useRef<object | null>(null);

  const report = useMemo(() => (reviewed ? accountReport([reviewed]) : null), [reviewed]);

  function setSite(next: Site) {
    setSiteState(next);
    setGames([]);
    setReviewed(null);
    setCurrent(null);
    setPhase("idle");
  }

  async function loadGames() {
    setError(null);
    setPhase("fetching");
    try {
      const fetch = site === "lichess" ? fetchLichessGames : fetchChesscomGames;
      // Spawn engines while the network call is in flight. Each costs about two
      // seconds of wasm startup, which would otherwise become visible latency.
      // The cache opens alongside rather than before, so neither waits.
      store.current ??= new SwappableCacheStore(openCacheStore());
      engine.current ??= new EnginePool({ store: store.current });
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

    // Abandon an in-flight run before another review can update this view.
    const run = {};
    activeRun.current = run;

    setError(null);
    setCurrent(game);
    setReviewed(null);
    setSelectedPly(null);
    setPhase("reviewing");
    setProgress({ done: 0, total: game.positions.length });
    store.current ??= new SwappableCacheStore(openCacheStore());
    engine.current ??= new EnginePool({ store: store.current });

    try {
      await reviewGameLazily({
        game,
        playerIsWhite: side === "white",
        analyser: engine.current,
        // No chess.com positions are pre-seeded. Completing the player's move
        // pairs first makes grades appear at twice the rate.
        playerMovesFirst: site === "chesscom",
        concurrency: engine.current.size,
        onUpdate: (nextReview, done, total) => {
          if (activeRun.current !== run) return;
          setReviewed(nextReview);
          setProgress({ done, total });
          // Select the first grade, but never move the board after a user click.
          setSelectedPly((selected) => selected ?? nextReview.positions[0]?.ply ?? null);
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

  const orientation = current ? (playerSide(current, username) ?? "white") : "white";

  /**
   * Whole-game figures are honest only once every reviewed-player move has a
   * grade. `orientation` derives from `username`, so any path that changes
   * source, account, or game must invalidate reviewed state the way `setSite`
   * does — otherwise this can read stale (018 §5.3).
   */
  const isComplete =
    current !== null && isReviewComplete(current, reviewed, orientation === "white");

  return {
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
  };
}
