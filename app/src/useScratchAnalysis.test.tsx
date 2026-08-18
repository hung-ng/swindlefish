import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { parsePgn, type ParsedGame } from "./lichess/pgn";
import type { Candidate } from "./engine/stockfish";
import { useScratchAnalysis } from "./useScratchAnalysis";

const game = parsePgn(`[Event "G"]
[Site "https://lichess.org/scratch1"]
[White "Alice"]
[Black "Bob"]
[Result "*"]
[WhiteElo "1400"]
[BlackElo "1700"]
[TimeControl "180+0"]

1. e4 { [%clk 0:02:55] } 1... e5 { [%clk 0:02:50] } *`);

const otherGame = parsePgn(`[Event "G"]
[Site "https://lichess.org/scratch2"]
[White "Alice"]
[Black "Bob"]
[Result "*"]
[WhiteElo "1400"]
[BlackElo "1700"]
[TimeControl "180+0"]

1. d4 { [%clk 0:02:55] } 1... d5 { [%clk 0:02:50] } *`);

function candidate(uci: string, evalCp = 0): Candidate {
  return { uci, pv: [uci], evalCp, isMate: false, rank: 1 };
}

function setup(
  gameValue: ParsedGame = game,
  gamePly: number | null = null,
  analyse = vi.fn().mockResolvedValue([candidate("e2e4")]),
  onFollowGameMove?: (ply: number) => void,
) {
  let id = 0;
  return renderHook(() =>
    useScratchAnalysis({
      game: gameValue,
      gamePly,
      analyser: { analyse },
      idFactory: () => `scratch-${++id}`,
      onFollowGameMove,
    }),
  );
}

describe("useScratchAnalysis", () => {
  it("anchors at the selected historical ply and appends before analysis finishes", async () => {
    const analyse = vi.fn(() => new Promise<Candidate[]>(() => {}));
    const { result } = setup(game, 1, analyse);

    act(() => result.current.play({ from: "c7", to: "c5" }));

    expect(result.current.origin).toMatchObject({ anchorPly: 1, fen: game.positions[0].fenAfter });
    expect(result.current.moves[0]).toMatchObject({
      ply: 2,
      uci: "c7c5",
      san: "c5",
      evaluation: { status: "queued" },
    });
    expect(result.current.selectedIndex).toBe(0);
    expect(result.current.announcement?.message).toBe("c5 exploration queued");
    await waitFor(() => expect(result.current.moves[0].evaluation.status).toBe("analyzing"));
  });

  it("follows the matching next game move without opening exploration", () => {
    const analyse = vi.fn().mockResolvedValue([candidate("e2e4")]);
    const onFollowGameMove = vi.fn();
    const { result } = setup(game, null, analyse, onFollowGameMove);

    act(() => result.current.play({ from: "e2", to: "e4" }));

    expect(onFollowGameMove).toHaveBeenCalledWith(1);
    expect(result.current.active).toBe(false);
    expect(result.current.moves).toEqual([]);
    expect(analyse).not.toHaveBeenCalled();
  });

  it("keeps one linear sequence after destructively removing its last move", () => {
    const { result } = setup();
    act(() => result.current.play({ from: "e2", to: "e4" }));
    act(() => result.current.play({ from: "e7", to: "e5" }));
    act(() => result.current.previous());
    expect(result.current.moves.map((move) => move.uci)).toEqual(["e2e4"]);
    act(() => result.current.play({ from: "c7", to: "c5" }));

    expect(result.current.moves.map((move) => move.uci)).toEqual(["e2e4", "c7c5"]);
    expect(result.current.moves.map((move) => move.ply)).toEqual([1, 2]);
  });

  it("removes exploration moves on Back and exits after the final move", () => {
    const { result } = setup();
    act(() => result.current.play({ from: "e2", to: "e4" }));
    act(() => result.current.play({ from: "e7", to: "e5" }));

    act(() => result.current.previous());
    expect(result.current.moves.map((move) => move.uci)).toEqual(["e2e4"]);
    expect(result.current.selectedIndex).toBe(0);
    act(() => result.current.previous());
    expect(result.current.active).toBe(false);
    expect(result.current.moves).toEqual([]);
    expect(result.current.selectedIndex).toBeNull();
    expect(result.current.currentFen).toBe(game.positions[0].fen);
  });

  it("truncates immediately when an earlier exploration move is selected", () => {
    const { result } = setup();
    act(() => result.current.play({ from: "e2", to: "e4" }));
    act(() => result.current.play({ from: "e7", to: "e5" }));
    act(() => result.current.play({ from: "g1", to: "f3" }));

    act(() => result.current.select(0));

    expect(result.current.moves.map((move) => move.uci)).toEqual(["e2e4"]);
    expect(result.current.selectedIndex).toBe(0);
    expect(result.current.currentFen).toBe(result.current.moves[0].fenAfter);
  });

  it("discards to the exact historical anchor", () => {
    const { result } = setup(game, 1);
    act(() => result.current.play({ from: "c7", to: "c5" }));
    act(() => result.current.discard());

    expect(result.current.active).toBe(false);
    expect(result.current.moves).toEqual([]);
    expect(result.current.currentFen).toBe(game.positions[0].fenAfter);
    expect(result.current.announcement?.message).toBe("Returned to game move 1");
  });

  it("clears on game changes and ignores stale search completions", async () => {
    const resolvers: Array<(value: Candidate[]) => void> = [];
    const analyse = vi.fn(() => new Promise<Candidate[]>((resolve) => resolvers.push(resolve)));
    let id = 0;
    const { result, rerender } = renderHook(
      ({ gameValue }) => useScratchAnalysis({
        game: gameValue,
        gamePly: null,
        analyser: { analyse },
        idFactory: () => `scratch-${++id}`,
      }),
      { initialProps: { gameValue: game } },
    );

    act(() => result.current.play({ from: "e2", to: "e4" }));
    await waitFor(() => expect(resolvers).toHaveLength(2));
    rerender({ gameValue: otherGame });
    expect(result.current.moves).toEqual([]);
    act(() => resolvers.forEach((resolve) => resolve([candidate("e2e4")])));
    await waitFor(() => expect(result.current.moves).toEqual([]));
  });

  it("retries only the selected failed move", async () => {
    const analyse = vi.fn()
      .mockRejectedValueOnce(new Error("worker stopped"))
      .mockResolvedValue([candidate("e2e4")]);
    const { result } = setup(game, null, analyse);
    act(() => result.current.play({ from: "e2", to: "e4" }));
    await waitFor(() => expect(result.current.moves[0].evaluation.status).toBe("failed"));
    const callsAfterFailure = analyse.mock.calls.length;
    act(() => result.current.retry(0));
    await waitFor(() => expect(result.current.moves[0].evaluation.status).toBe("ready"));
    expect(analyse.mock.calls.length).toBe(callsAfterFailure + 2);
  });

  it.each(["q", "r", "b", "n"] as const)("waits for a %s promotion choice", (piece) => {
    const promotionGame: ParsedGame = {
      ...game,
      id: `promotion-${piece}`,
      positions: [{
        ...game.positions[0],
        fen: "8/P7/8/8/8/8/7k/K7 w - - 0 1",
        ply: 1,
      }],
    };
    const { result } = setup(promotionGame);

    act(() => result.current.play({ from: "a7", to: "a8" }));
    expect(result.current.promotion).toEqual({ from: "a7", to: "a8" });
    expect(result.current.moves).toEqual([]);
    act(() => result.current.choosePromotion(piece));
    expect(result.current.moves[0].uci).toBe(`a7a8${piece}`);
  });

  it("freezes side-specific berserk clocks at the origin", () => {
    const berserk = parsePgn(`[Event "G"]
[Site "https://lichess.org/berserk-scratch"]
[White "Alice"]
[Black "Bob"]
[Result "*"]
[WhiteElo "1400"]
[BlackElo "1700"]
[WhiteBerserk "true"]
[TimeControl "180+2"]

1. e4 { [%clk 0:01:25] } 1... e5 { [%clk 0:02:55] } *`);
    const { result } = setup(berserk);
    act(() => result.current.play({ from: "e2", to: "e4" }));
    expect(result.current.origin).toMatchObject({ whiteClock: 90, blackClock: 180 });
  });

  it("has no persistence or saved-tree surface", () => {
    const { result } = setup();
    expect(Object.keys(result.current)).not.toEqual(
      expect.arrayContaining(["tree", "variations", "storageWarning", "deleteNode"]),
    );
  });
});
