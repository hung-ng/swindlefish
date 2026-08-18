import { Chess } from "chess.js";
import { describe, expect, it, vi } from "vitest";
import type { Candidate } from "../engine/stockfish";
import { evaluateScratchMove } from "./scratchEvaluation";

const START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const E4_FEN = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1";
function candidate(uci: string, evalCp: number): Candidate {
  return { uci, pv: [uci], evalCp, isMate: false, rank: 1 };
}

describe("evaluateScratchMove", () => {
  it("freezes both origin clocks and requests interactive facts", async () => {
    const analyse = vi
      .fn()
      .mockResolvedValueOnce([candidate("e2e4", 40)])
      .mockResolvedValueOnce([candidate("e7e5", -20)]);
    const result = await evaluateScratchMove({
      parentFen: START_FEN,
      childFen: E4_FEN,
      playedUci: "e2e4",
      origin: { anchorPly: null, fen: START_FEN, whiteClock: 12, blackClock: 45 },
      whiteRating: 1400,
      blackRating: 1700,
      initialClock: 180,
      analyser: { analyse },
    });
    expect(result.before.stmClock).toBe(12);
    expect(result.after?.stmClock).toBe(45);
    expect(analyse).toHaveBeenNthCalledWith(1, START_FEN, 20, "interactive");
    expect(analyse).toHaveBeenNthCalledWith(2, E4_FEN, 20, "interactive");
  });

  it("never awards Great or Brilliant to a scratch move", async () => {
    const narrow = [candidate("e2e4", 400)];
    const result = await evaluateScratchMove({
      parentFen: START_FEN,
      childFen: E4_FEN,
      playedUci: "e2e4",
      origin: { anchorPly: null, fen: START_FEN, whiteClock: 60, blackClock: 60 },
      whiteRating: 1500,
      blackRating: 1500,
      initialClock: 180,
      analyser: { analyse: vi.fn().mockResolvedValueOnce(narrow).mockResolvedValueOnce([candidate("e7e5", -400)]) },
    });
    expect(result.classification.label).toBe("best");
  });

  it("scores checkmate exactly without searching the terminal child", async () => {
    const board = new Chess();
    for (const move of ["f3", "e5", "g4", "Qh4#"]) board.move(move);
    const parent = new Chess();
    for (const move of ["f3", "e5", "g4"]) parent.move(move);
    const analyse = vi.fn().mockResolvedValue([candidate("d8h4", 900)]);
    const result = await evaluateScratchMove({
      parentFen: parent.fen(),
      childFen: board.fen(),
      playedUci: "d8h4",
      origin: { anchorPly: 3, fen: parent.fen(), whiteClock: 170, blackClock: 175 },
      whiteRating: 1500,
      blackRating: 1500,
      initialClock: 180,
      analyser: { analyse },
      childBoard: board,
    });
    expect(result.scoreAfter).toBe(1);
    expect(result.terminal).toBe("checkmate");
    expect(analyse).toHaveBeenCalledTimes(1);
    expect(analyse).toHaveBeenCalledWith(parent.fen(), 20, "interactive");
  });
});
