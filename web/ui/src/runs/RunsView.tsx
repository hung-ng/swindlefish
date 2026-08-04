import { useEffect, useMemo, useState } from "react";
import { Board } from "@swindlefish/shared";
import { api } from "../api";
import { AnalysisPanel } from "../panels/AnalysisPanel";
import type { Analysis, AnalysisRequest, Baseline, RunPosition, RunSummary } from "../types";

/**
 * Free-baseline AUCs from ADR 011, shown beside every score so the reader can
 * see what the pipeline is competing with. Clock advantage alone separates
 * escapes from severity-matched controls at 0.808, against 0.822 for the full
 * pipeline.
 */
const AUC = {
  clock_advantage: 0.808,
  ply: 0.59,
  pressure: 0.551,
  eval_cp: 0.498,
  rating_advantage: 0.483,
};

function requestFor(position: RunPosition): AnalysisRequest {
  return {
    fen: position.fen,
    stm_rating: position.stm_rating,
    opp_rating: position.opp_rating,
    stm_clock: position.stm_clock,
    opp_clock: position.opp_clock,
    base_seconds: position.base_seconds,
    increment: position.increment,
    ply: position.ply,
  };
}

function baselinesFor(position: RunPosition | null): Baseline[] {
  if (!position) return [];
  return [
    {
      key: "clock_advantage",
      label: "Clock advantage (s)",
      value: position.clock_advantage,
      scramble_auc: AUC.clock_advantage,
      note: null,
    },
    {
      key: "eval_cp",
      label: "Stockfish eval (cp)",
      value: position.eval_cp,
      scramble_auc: AUC.eval_cp,
      note: null,
    },
    {
      key: "ply",
      label: "Ply",
      value: position.ply,
      scramble_auc: AUC.ply,
      note: null,
    },
    {
      key: "pressure",
      label: "Time resource",
      value: position.pressure,
      scramble_auc: AUC.pressure,
      note: null,
    },
    {
      key: "rating_advantage",
      label: "Rating advantage",
      value: position.stm_rating - position.opp_rating,
      scramble_auc: AUC.rating_advantage,
      note: null,
    },
  ];
}

export function RunsView() {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [activeRun, setActiveRun] = useState<string | null>(null);
  const [positions, setPositions] = useState<RunPosition[]>([]);
  const [selected, setSelected] = useState<RunPosition | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [groupFilter, setGroupFilter] = useState("all");
  const [stratumFilter, setStratumFilter] = useState("all");
  const [preview, setPreview] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .listRuns()
      .then((result) => {
        if (active) setRuns(result.runs);
      })
      .catch(() => {
        if (active) setRuns([]);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!selected) return undefined;
    let active = true;
    setAnalysis(null);
    setLoading(true);
    setError(null);
    api
      .analyse(requestFor(selected))
      .then((result) => {
        if (active) setAnalysis(result);
      })
      .catch((caught) => {
        if (active) setError(caught instanceof Error ? caught.message : String(caught));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selected]);

  const shown = useMemo(
    () =>
      positions.filter(
        (position) =>
          (groupFilter === "all" || position.group === groupFilter) &&
          (stratumFilter === "all" || String(position.stratum) === stratumFilter),
      ),
    [groupFilter, positions, stratumFilter],
  );

  async function openRun(name: string) {
    setActiveRun(name);
    setError(null);
    try {
      const result = await api.getRun(name);
      setPositions(result.positions);
      setSelected(result.positions[0] ?? null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : String(caught));
    }
  }

  return (
    <section className="runs-view" aria-labelledby="runs-heading">
      <header className="view-heading runs-heading">
        <div>
          <h2 id="runs-heading">Measurement runs</h2>
          <p>Open sampled positions in the same clock strata used by ADR 011.</p>
        </div>
        <span className="count-readout">{shown.length.toLocaleString()} positions</span>
      </header>

      <div className="run-rail" aria-label="Available runs">
        {runs.map((run) => (
          <button
            type="button"
            className={run.name === activeRun ? "is-active" : undefined}
            key={run.name}
            onClick={() => {
              void openRun(run.name);
            }}
          >
            <strong>{run.name}</strong>
            <span>{run.escapes} escapes / {run.controls} controls</span>
          </button>
        ))}
        {runs.length === 0 ? <p>No compatible run parquets found in data/.</p> : null}
      </div>

      {positions.length > 0 ? (
        <div className="run-filters">
          <label>
            Group
            <select value={groupFilter} onChange={(event) => setGroupFilter(event.target.value)}>
              <option value="all">All groups</option>
              <option value="escape">Escapes</option>
              <option value="control">Controls</option>
            </select>
          </label>
          <label>
            Clock stratum
            <select
              value={stratumFilter}
              onChange={(event) => setStratumFilter(event.target.value)}
            >
              <option value="all">All strata</option>
              <option value="0">1 — lowest advantage</option>
              <option value="1">2</option>
              <option value="2">3</option>
              <option value="3">4 — highest advantage</option>
            </select>
          </label>
        </div>
      ) : null}

      {error && !selected ? <p className="error-message" role="alert">{error}</p> : null}

      {positions.length > 0 ? (
        <div className="run-workbench">
          <aside className="position-list" aria-label="Run positions">
            {shown.map((position) => (
              <button
                type="button"
                className={selected === position ? "is-selected" : undefined}
                key={`${position.game_id}-${position.ply}`}
                onClick={() => setSelected(position)}
              >
                <span>{position.group}</span>
                <strong>ply {position.ply}</strong>
                <small>
                  clock {position.clock_advantage.toFixed(0)}s · eval {position.eval_cp}
                </small>
              </button>
            ))}
          </aside>
          <div className="run-board">
            {selected ? <Board fen={selected.fen} previewMove={preview ?? undefined} /> : null}
          </div>
          <div className="run-analysis">
            <AnalysisPanel
              baselines={baselinesFor(selected)}
              analysis={analysis}
              loading={loading}
              error={error}
              stratum={selected?.stratum}
              onPreviewMove={setPreview}
            />
          </div>
        </div>
      ) : null}
    </section>
  );
}
