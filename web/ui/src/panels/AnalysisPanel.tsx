import { useState } from "react";
import { WinProbCurve } from "@swindlefish/shared";
import type { Analysis, Baseline } from "../types";
import { BaselineStrip } from "./BaselineStrip";
import { Candidates } from "./Candidates";
import { Replies } from "./Replies";

interface AnalysisPanelProps {
  baselines: Baseline[];
  analysis: Analysis | null;
  loading: boolean;
  error: string | null;
  stratum?: number | null;
  onPreviewMove: (uci: string | null) => void;
}

export function AnalysisPanel({
  baselines,
  analysis,
  loading,
  error,
  stratum,
  onPreviewMove,
}: AnalysisPanelProps) {
  const [selected, setSelected] = useState<string | null>(null);
  const candidates = analysis?.candidates ?? [];
  const active = candidates.find((candidate) => candidate.uci === selected) ?? candidates[0] ?? null;

  return (
    <div className="analysis-panel">
      <BaselineStrip baselines={baselines} stratum={stratum} />
      {error ? <p className="error-message" role="alert">{error}</p> : null}
      {loading ? <div className="analysis-loading"><span />Scoring this position…</div> : null}
      {analysis ? (
        <>
          <Candidates
            candidates={candidates}
            selected={active?.uci ?? null}
            onSelect={setSelected}
            onPreview={onPreviewMove}
          />
          <Replies
            candidate={active}
            caveat={analysis.maia_clock_caveat}
            onPreviewMove={onPreviewMove}
          />
          <WinProbCurve
            evalCp={active?.eval_cp ?? null}
            practicalScore={active?.practical_score ?? null}
          />
        </>
      ) : null}
    </div>
  );
}
