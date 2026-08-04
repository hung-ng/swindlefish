import { useEffect, useState } from "react";
import { Board } from "@swindlefish/shared";
import { api } from "./api";
import { AnalysisPanel } from "./panels/AnalysisPanel";
import type { Analysis, AnalysisRequest, Baseline, GameDetail } from "./types";

interface GameViewProps {
  gameId: string;
  onBack: () => void;
}

function Icon({ kind }: { kind: "first" | "previous" | "next" | "last" }) {
  const previous = kind === "first" || kind === "previous";
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true">
      {kind === "first" || kind === "last" ? (
        <path d={previous ? "M5 4v12" : "M15 4v12"} />
      ) : null}
      <path d={previous ? "m13 5-6 5 6 5" : "m7 5 6 5-6 5"} />
    </svg>
  );
}

function formatClock(seconds: number | null): string {
  if (seconds === null) return "—:—";
  const value = Math.max(0, Math.round(seconds));
  return `${Math.floor(value / 60)}:${String(value % 60).padStart(2, "0")}`;
}

function analysisRequest(game: GameDetail, positionIndex: number): AnalysisRequest {
  const position = game.positions[positionIndex];
  const whiteToMove = position.ply % 2 === 0;
  return {
    fen: position.fen,
    stm_rating: (whiteToMove ? game.white_rating : game.black_rating) ?? 1500,
    opp_rating: (whiteToMove ? game.black_rating : game.white_rating) ?? 1500,
    stm_clock: position.stm_clock ?? game.base_seconds,
    opp_clock: position.opp_clock ?? game.base_seconds,
    base_seconds: game.base_seconds,
    increment: game.increment,
    ply: position.ply,
  };
}

export function GameView({ gameId, onBack }: GameViewProps) {
  const [game, setGame] = useState<GameDetail | null>(null);
  const [plyIndex, setPlyIndex] = useState(0);
  const [baselines, setBaselines] = useState<Baseline[]>([]);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [gameError, setGameError] = useState<string | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [preview, setPreview] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api.getGame(gameId).then((result) => {
      if (active) setGame(result);
    }).catch((caught) => {
      if (active) setGameError(caught instanceof Error ? caught.message : String(caught));
    });
    return () => { active = false; };
  }, [gameId]);

  const position = game?.positions[plyIndex] ?? null;

  useEffect(() => {
    if (!game) return;
    void api.prefetch(game.game_id, 0).catch(() => undefined);
    return () => {
      void api.prefetch(game.game_id, game.positions.length).catch(() => undefined);
    };
  }, [game]);

  useEffect(() => {
    if (!game || !position) return undefined;
    let active = true;
    setBaselines([]);
    api.getBaselines(game.game_id, position.ply).then((result) => {
      if (active) setBaselines(result.baselines);
    }).catch(() => {
      if (active) setBaselines([]);
    });
    return () => { active = false; };
  }, [game, position]);

  useEffect(() => {
    if (!game || !position) return undefined;
    let active = true;
    setAnalysis(null);
    setAnalysisError(null);
    setLoading(true);
    api.analyse(analysisRequest(game, plyIndex)).then((result) => {
      if (active) setAnalysis(result);
    }).catch((caught) => {
      if (active) setAnalysisError(caught instanceof Error ? caught.message : String(caught));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [game, plyIndex, position]);

  if (!game || !position) {
    return <section className="empty-state"><span>Loading game</span><p>{gameError}</p></section>;
  }

  const lastMove = plyIndex > 0 ? game.positions[plyIndex - 1].played_uci : null;
  const lastMoveSquares = lastMove
    ? ([lastMove.slice(0, 2), lastMove.slice(2, 4)] as [string, string])
    : undefined;
  const whiteToMove = position.ply % 2 === 0;

  return (
    <section className="game-workbench">
      <div className="board-column">
        <header className="match-header">
          <button type="button" className="text-button" onClick={onBack}>← Import</button>
          <div>
            <span>Matchup</span>
            <strong>{game.white} <i>{game.white_rating ?? "?"}</i> / {game.black} <i>{game.black_rating ?? "?"}</i></strong>
          </div>
          <div>
            <span>Time control</span>
            <strong>{game.time_control || "unknown"}</strong>
          </div>
        </header>
        <div className="board-frame">
          <Board fen={position.fen} lastMove={lastMoveSquares} previewMove={preview ?? undefined} />
        </div>
        <div className="ply-controls">
          <span>Ply navigation</span>
          <div>
            <button type="button" aria-label="First ply" disabled={plyIndex === 0} onClick={() => setPlyIndex(0)}><Icon kind="first" /></button>
            <button type="button" aria-label="Previous ply" disabled={plyIndex === 0} onClick={() => setPlyIndex((value) => Math.max(0, value - 1))}><Icon kind="previous" /></button>
            <strong><b>{position.ply}</b> / {game.positions.length - 1}</strong>
            <button type="button" aria-label="Next ply" disabled={plyIndex === game.positions.length - 1} onClick={() => setPlyIndex((value) => Math.min(game.positions.length - 1, value + 1))}><Icon kind="next" /></button>
            <button type="button" aria-label="Last ply" disabled={plyIndex === game.positions.length - 1} onClick={() => setPlyIndex(game.positions.length - 1)}><Icon kind="last" /></button>
          </div>
        </div>
        <div className="clock-strip">
          <div><span>Side to move</span><strong>{formatClock(position.stm_clock)}</strong><small>{whiteToMove ? game.white : game.black}</small></div>
          <div><span>Ply</span><strong>{position.ply}</strong><small>{whiteToMove ? "White" : "Black"} to move</small></div>
          <div><span>Opponent</span><strong>{formatClock(position.opp_clock)}</strong><small>{whiteToMove ? game.black : game.white}</small></div>
        </div>
      </div>
      <div className="analysis-column">
        <AnalysisPanel
          baselines={baselines}
          analysis={analysis}
          loading={loading}
          error={analysisError}
          onPreviewMove={setPreview}
        />
      </div>
    </section>
  );
}
