import { useCallback, useMemo, useRef, useState } from "react";
import { SwappableCacheStore } from "./engine/cacheStore";
import { openCacheStore } from "./engine/idbCacheStore";
import { EnginePool } from "./engine/stockfish";
import type { ParsedGame } from "./lichess/pgn";
import { isReviewComplete } from "./review/completion";
import { reviewGameLazily } from "./review/lazy";
import type { Analyser } from "./review/pipeline";
import type { ReviewedGame } from "./review/verdict";
import type { Site } from "./session";

interface Analysis {
  current: ParsedGame;
  orientation: "white" | "black";
  reviewed: ReviewedGame | null;
  progress: { done: number; total: number } | null;
}

export function useGameAnalysis() {
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const activeRun = useRef<object | null>(null);
  const engine = useRef<EnginePool | null>(null);
  const store = useRef<SwappableCacheStore | null>(null);

  // A replacement pool can reuse the open cache after an engine failure.
  const getPool = useCallback(() => {
    store.current ??= new SwappableCacheStore(openCacheStore());
    engine.current ??= new EnginePool({ store: store.current });
    return engine.current;
  }, []);

  const analyser = useMemo<Analyser>(() => ({
    analyse: (fen, multipv, priority) => getPool().analyse(fen, multipv, priority),
  }), [getPool]);

  function stop() {
    activeRun.current = null;
    setAnalysis(null);
  }

  async function start(game: ParsedGame, orientation: Analysis["orientation"], site: Site) {
    const run = { current: game, orientation };
    activeRun.current = run;
    setAnalysis({ ...run, reviewed: null, progress: { done: 0, total: game.positions.length } });

    try {
      const pool = getPool();
      const reviewed = await reviewGameLazily({
        game,
        playerIsWhite: orientation === "white",
        analyser: pool,
        // Chess.com supplies no evaluations. Search the player's move pairs first.
        playerMovesFirst: site === "chesscom",
        concurrency: pool.size,
        onUpdate: (reviewed, done, total) => {
          if (activeRun.current === run) {
            setAnalysis({ ...run, reviewed, progress: { done, total } });
          }
        },
        shouldStop: () => activeRun.current !== run,
      });
      if (activeRun.current === run) {
        setAnalysis({ ...run, reviewed, progress: null });
      }
    } catch (cause) {
      if (activeRun.current !== run) return;
      engine.current?.dispose();
      engine.current = null;
      stop();
      throw cause;
    }
  }

  const current = analysis?.current ?? null;
  const reviewed = analysis?.reviewed ?? null;
  const orientation = analysis?.orientation ?? "white";
  return {
    current,
    reviewed,
    orientation,
    progress: analysis?.progress ?? null,
    isComplete: current !== null && isReviewComplete(current, reviewed, orientation === "white"),
    analyser,
    warm: getPool,
    start,
    stop,
  };
}
