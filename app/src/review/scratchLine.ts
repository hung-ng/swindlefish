import type { ScratchEvaluation } from "./scratchEvaluation";

export interface ScratchOrigin {
  anchorPly: number | null;
  fen: string;
  whiteClock: number | null;
  blackClock: number | null;
}

export type ScratchEvaluationState =
  | { status: "queued" }
  | { status: "analyzing" }
  | { status: "ready"; evaluation: ScratchEvaluation }
  | { status: "failed"; message: string };

export interface ScratchMove {
  id: string;
  ply: number;
  moverIsWhite: boolean;
  uci: string;
  san: string;
  fenBefore: string;
  fenAfter: string;
  evaluation: ScratchEvaluationState;
}

export interface ScratchRow {
  number: number;
  white?: ScratchMove;
  black?: ScratchMove;
}

export function pairScratchMoves(moves: ScratchMove[]): ScratchRow[] {
  const rows: ScratchRow[] = [];
  for (const move of moves) {
    const number = Math.ceil(move.ply / 2);
    let row = rows[rows.length - 1];
    if (!row || row.number !== number) {
      row = { number };
      rows.push(row);
    }
    if (move.moverIsWhite) row.white = move;
    else row.black = move;
  }
  return rows;
}
