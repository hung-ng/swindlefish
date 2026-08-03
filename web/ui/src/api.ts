import type {
  Analysis,
  AnalysisRequest,
  Baseline,
  GameDetail,
  GameSummary,
  RunPosition,
  RunSummary,
} from "./types";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => ({ detail: response.statusText }))) as {
      detail?: string;
    };
    throw new Error(body.detail ?? `Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export const api = {
  importGames: (source: string, username: string, limit: number) =>
    request<{ games: GameSummary[] }>("/api/import", {
      method: "POST",
      body: JSON.stringify({ source, username, limit }),
    }),
  getGame: (gameId: string) =>
    request<GameDetail>(`/api/games/${encodeURIComponent(gameId)}`),
  getBaselines: (gameId: string, ply: number) =>
    request<{ baselines: Baseline[] }>(
      `/api/games/${encodeURIComponent(gameId)}/positions/${ply}/baselines`,
    ),
  analyse: (body: AnalysisRequest) =>
    request<Analysis>("/api/analysis", { method: "POST", body: JSON.stringify(body) }),
  prefetch: (gameId: string, fromPly: number) =>
    request<{ scheduled: number }>(`/api/games/${encodeURIComponent(gameId)}/prefetch`, {
      method: "POST",
      body: JSON.stringify({ from_ply: fromPly }),
    }),
  listRuns: () => request<{ runs: RunSummary[] }>("/api/runs"),
  getRun: (name: string) =>
    request<{ positions: RunPosition[] }>(`/api/runs/${encodeURIComponent(name)}`),
};
