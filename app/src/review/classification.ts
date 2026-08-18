import { Chess } from "chess.js";
import {
  HOLD_THRESHOLD_CP,
  isNarrow,
} from "../engine/narrowness";
import type { Candidate } from "../engine/stockfish";
import { materialFrom } from "./material";

export type MoveLabel =
  | "brilliant"
  | "great"
  | "best"
  | "good"
  | "inaccuracy"
  | "mistake"
  | "blunder";

export type MoveSymbol = "!!" | "!" | "★" | "?!" | "?" | "??" | null;
export type MoveScope = "reviewed-game" | "opponent-game" | "scratch";
export type AnnotationTone = "positive" | "negative";
export type CandidateEvidence = "pending" | "best-only" | "full";

export interface MoveClassification {
  label: MoveLabel;
  symbol: MoveSymbol;
  /** Rounded practical points lost, in the user-facing 0–100 currency. */
  pointsLost: number;
  achievement: boolean;
}

export const LABEL_COPY: Record<MoveLabel, { name: string; symbol: MoveSymbol }> = {
  brilliant: { name: "Brilliant", symbol: "!!" },
  great: { name: "Great find", symbol: "!" },
  best: { name: "Best", symbol: "★" },
  good: { name: "Good", symbol: null },
  inaccuracy: { name: "Inaccuracy", symbol: "?!" },
  mistake: { name: "Mistake", symbol: "?" },
  blunder: { name: "Blunder", symbol: "??" },
};

/** Exact expected-point bands, expressed internally on the 0–1 scale. */
export function baseLabelFor(cost: number): MoveLabel {
  if (cost >= 0.25) return "blunder";
  if (cost > 0.1) return "mistake";
  if (cost > 0.05) return "inaccuracy";
  return "good";
}

export function annotationFor(
  classification: MoveClassification | null,
): { symbol: Exclude<MoveSymbol, null>; tone: AnnotationTone } | null {
  if (!classification?.symbol) return null;
  return {
    symbol: classification.symbol,
    tone:
      classification.label === "brilliant" ||
      classification.label === "great" ||
      classification.label === "best"
        ? "positive"
        : "negative",
  };
}

function result(label: MoveLabel, cost: number, achievement = false): MoveClassification {
  return {
    label,
    symbol: LABEL_COPY[label].symbol,
    pointsLost: Math.round(cost * 100),
    achievement,
  };
}

/**
 * Material the mover gives up after their move and the opponent's accepted
 * reply. Principal variations are engine evidence only; this never enters the
 * fitted practical model.
 */
export function acceptedSacrificePawns(args: {
  beforeFen: string;
  playedUci: string;
  pv: string[];
}): number | null {
  if (args.pv[0] !== args.playedUci || args.pv.length < 2) return null;
  const before = materialFrom(args.beforeFen).advantage;
  const board = new Chess(args.beforeFen);
  const mover = board.turn();

  try {
    for (const uci of args.pv.slice(0, 2)) {
      const move = board.move({
        from: uci.slice(0, 2),
        to: uci.slice(2, 4),
        promotion: uci[4] as "q" | "r" | "b" | "n" | undefined,
      });
      if (!move) return null;
    }
  } catch {
    return null;
  }

  const after = materialFrom(board.fen()).advantage;
  const moverDelta = mover === "w" ? after - before : before - after;
  return Math.max(0, -moverDelta);
}

export interface ClassifyMoveInput {
  cost: number;
  scoreBefore: number;
  scoreAfter: number;
  playedUci: string;
  beforeFen: string;
  candidates: Candidate[] | null;
  candidateEvidence: CandidateEvidence;
  scope: MoveScope;
  brilliantEnabled: boolean;
}

/** One precedence-ordered source of truth for every displayed move label. */
export function classifyMove(input: ClassifyMoveInput): MoveClassification | null {
  const {
    cost,
    scoreBefore,
    scoreAfter,
    playedUci,
    beforeFen,
    candidates,
    candidateEvidence,
    scope,
    brilliantEnabled,
  } = input;
  const positiveBand = cost <= 0.02;

  if (positiveBand && candidateEvidence === "pending") return null;

  const playedCandidate = candidates?.find((candidate) => candidate.uci === playedUci);

  if (
    positiveBand &&
    candidateEvidence === "full" &&
    scope === "reviewed-game" &&
    brilliantEnabled &&
    scoreAfter >= 0.35 &&
    scoreBefore < 0.9 &&
    playedCandidate &&
    (acceptedSacrificePawns({
      beforeFen,
      playedUci,
      pv: playedCandidate.pv,
    }) ?? 0) >= 2
  ) {
    return result("brilliant", cost, true);
  }

  if (
    positiveBand &&
    candidateEvidence === "full" &&
    scope === "reviewed-game" &&
    candidates &&
    isNarrow(candidates) &&
    playedCandidate &&
    playedCandidate.evalCp >= HOLD_THRESHOLD_CP
  ) {
    return result("great", cost, true);
  }

  if (positiveBand && candidates?.[0]?.uci === playedUci) {
    return result("best", cost);
  }

  return result(baseLabelFor(cost), cost);
}
