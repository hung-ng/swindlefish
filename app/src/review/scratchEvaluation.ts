import { Chess } from "chess.js";
import { countWinPreserving, isNarrow } from "../engine/narrowness";
import type { Candidate } from "../engine/stockfish";
import { MULTI_PV } from "../engine/uci";
import { practicalScore, type PracticalInput } from "../model/winprob";
import { classifyMove, type MoveClassification } from "./classification";
import { gradeMove } from "./grade";
import { scratchModelInput } from "./modelInput";
import type { Analyser } from "./pipeline";
import type { ScratchOrigin } from "./scratchLine";

export interface ScratchEvaluation {
  before: PracticalInput;
  after: PracticalInput | null;
  scoreBefore: number;
  scoreAfter: number;
  cost: number;
  classification: MoveClassification;
  k: number | null;
  candidateCount: number;
  narrowNote: string | null;
  wasNarrowWin: boolean;
  beforeCandidates: Candidate[];
  afterCandidates: Candidate[];
  terminal: "checkmate" | "draw" | null;
}

function bestEval(candidates: Candidate[]): number {
  return candidates[0]?.evalCp ?? 0;
}

function terminalScore(board: Chess): { score: number; kind: ScratchEvaluation["terminal"] } | null {
  if (board.isCheckmate()) return { score: 1, kind: "checkmate" };
  if (
    board.isStalemate() ||
    board.isInsufficientMaterial() ||
    board.isThreefoldRepetition() ||
    board.isDrawByFiftyMoves()
  ) {
    return { score: 0.5, kind: "draw" };
  }
  return null;
}

export async function evaluateScratchMove(args: {
  parentFen: string;
  childFen: string;
  playedUci: string;
  origin: ScratchOrigin;
  whiteRating: number | null;
  blackRating: number | null;
  initialClock: number | null;
  /** The game's TimeControl header and increment, for the v3.4 curve. */
  timeControl?: string | null;
  increment?: number | null;
  analyser: Analyser;
  /** A history-bearing board after the move, needed for repetition. */
  childBoard?: Chess;
  /** Reuse a parent's already-known position facts when available. */
  beforeCandidates?: Candidate[];
}): Promise<ScratchEvaluation> {
  const childBoard = args.childBoard ?? new Chess(args.childFen);
  const terminal = terminalScore(childBoard);
  const beforePromise = args.beforeCandidates
    ? Promise.resolve(args.beforeCandidates)
    : args.analyser.analyse(args.parentFen, MULTI_PV, "interactive");
  const afterPromise = terminal
    ? Promise.resolve<Candidate[]>([])
    : args.analyser.analyse(args.childFen, MULTI_PV, "interactive");
  const [beforeCandidates, afterCandidates] = await Promise.all([
    beforePromise,
    afterPromise,
  ]);

  const sideToMove = args.parentFen.split(" ")[1] === "b" ? "b" : "w";
  const before = scratchModelInput({
    fen: args.parentFen,
    evalCp: bestEval(beforeCandidates),
    sideToMove,
    whiteRating: args.whiteRating,
    blackRating: args.blackRating,
    whiteClock: args.origin.whiteClock,
    blackClock: args.origin.blackClock,
    initialClock: args.initialClock,
    timeControl: args.timeControl,
    increment: args.increment,
  });

  if (terminal) {
    const scoreBefore = practicalScore(before);
    const cost = Math.max(0, scoreBefore - terminal.score);
    const classification = classifyMove({
      cost,
      scoreBefore,
      scoreAfter: terminal.score,
      playedUci: args.playedUci,
      beforeFen: args.parentFen,
      candidates: beforeCandidates,
      candidateEvidence: "full",
      scope: "scratch",
      brilliantEnabled: false,
    })!;
    const k = beforeCandidates.length ? countWinPreserving(beforeCandidates) : null;
    return {
      before,
      after: null,
      scoreBefore,
      scoreAfter: terminal.score,
      cost,
      classification,
      k,
      candidateCount: beforeCandidates.length,
      narrowNote:
        cost > 0.1 && isNarrow(beforeCandidates)
          ? `narrow: ${k} of ${beforeCandidates.length} moves held the win here`
          : null,
      wasNarrowWin: isNarrow(beforeCandidates),
      beforeCandidates,
      afterCandidates,
      terminal: terminal.kind,
    };
  }

  const graded = gradeMove({
    before,
    afterEvalCp: bestEval(afterCandidates),
    afterIsMate: afterCandidates[0]?.isMate ?? false,
    afterFen: args.childFen,
    candidates: beforeCandidates,
  });
  const classification = classifyMove({
    cost: graded.cost,
    scoreBefore: graded.scoreBefore,
    scoreAfter: graded.scoreAfter,
    playedUci: args.playedUci,
    beforeFen: args.parentFen,
    candidates: beforeCandidates,
    candidateEvidence: "full",
    scope: "scratch",
    brilliantEnabled: false,
  })!;
  const afterSide = sideToMove === "w" ? "b" : "w";
  const after = scratchModelInput({
    fen: args.childFen,
    evalCp: bestEval(afterCandidates),
    sideToMove: afterSide,
    whiteRating: args.whiteRating,
    blackRating: args.blackRating,
    whiteClock: args.origin.whiteClock,
    blackClock: args.origin.blackClock,
    initialClock: args.initialClock,
    timeControl: args.timeControl,
    increment: args.increment,
  });

  return {
    before,
    after,
    scoreBefore: graded.scoreBefore,
    scoreAfter: graded.scoreAfter,
    cost: graded.cost,
    classification,
    k: graded.k,
    candidateCount: graded.candidateCount,
    narrowNote: graded.narrowNote,
    wasNarrowWin: isNarrow(beforeCandidates),
    beforeCandidates,
    afterCandidates,
    terminal: null,
  };
}
