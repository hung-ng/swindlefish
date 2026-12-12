import { Chess } from "chess.js";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ParsedGame } from "./lichess/pgn";
import { evaluateScratchMove } from "./review/scratchEvaluation";
import type { ScratchMove, ScratchOrigin } from "./review/scratchLine";
import type { Analyser } from "./review/pipeline";

export type PromotionPiece = "q" | "r" | "b" | "n";

export interface ScratchAnnouncement {
  sequence: number;
  message: string;
}

export interface ScratchAnalysis {
  active: boolean;
  origin: ScratchOrigin | null;
  moves: ScratchMove[];
  selectedIndex: number | null;
  currentMove: ScratchMove | null;
  currentFen: string;
  promotion: { from: string; to: string } | null;
  announcement: ScratchAnnouncement | null;
  play(move: {
    from: string;
    to: string;
    promotion?: PromotionPiece;
  }): void;
  select(index: number): void;
  previous(): void;
  retry(index: number): void;
  discard(): void;
  choosePromotion(piece: PromotionPiece): void;
  cancelPromotion(): void;
}

function initialFen(game: ParsedGame): string {
  return game.positions[0]?.fen ?? new Chess().fen();
}

function gameFen(game: ParsedGame, ply: number | null): string {
  if (ply === null) return initialFen(game);
  return game.positions.find((position) => position.ply === ply)?.fenAfter ?? initialFen(game);
}

function originAt(game: ParsedGame, ply: number | null): ScratchOrigin {
  if (ply === null) {
    return {
      anchorPly: null,
      fen: initialFen(game),
      whiteClock: game.positions[0]?.whiteClock ?? game.initialClock,
      blackClock: game.positions[0]?.blackClock ?? game.initialClock,
    };
  }
  const position = game.positions.find((entry) => entry.ply === ply);
  return {
    anchorPly: ply,
    fen: gameFen(game, ply),
    whiteClock: position?.whiteClockAfter ?? position?.whiteClock ?? game.initialClock,
    blackClock: position?.blackClockAfter ?? position?.blackClock ?? game.initialClock,
  };
}

function returnedToGame(ply: number | null): string {
  return ply === null
    ? "Returned to game start"
    : `Returned to game move ${Math.ceil(ply / 2)}`;
}

/** Replay real history through the anchor, then the selected scratch prefix. */
function boardAt(
  game: ParsedGame,
  origin: ScratchOrigin,
  moves: ScratchMove[],
  selectedIndex: number | null,
): Chess {
  const board = new Chess(initialFen(game));
  for (const position of game.positions) {
    if (origin.anchorPly === null || position.ply > origin.anchorPly) break;
    board.move({
      from: position.uci.slice(0, 2),
      to: position.uci.slice(2, 4),
      promotion: position.uci[4] as PromotionPiece | undefined,
    });
  }
  if (selectedIndex !== null) {
    for (const move of moves.slice(0, selectedIndex + 1)) {
      board.move({
        from: move.uci.slice(0, 2),
        to: move.uci.slice(2, 4),
        promotion: move.uci[4] as PromotionPiece | undefined,
      });
    }
  }
  return board;
}

function defaultId(): string {
  return globalThis.crypto?.randomUUID?.() ?? `scratch-${Date.now()}`;
}

export function useScratchAnalysis(options: {
  game: ParsedGame;
  gamePly: number | null;
  analyser: Analyser;
  idFactory?: () => string;
  onFollowGameMove?: (ply: number) => void;
}): ScratchAnalysis {
  const { game, gamePly, analyser, onFollowGameMove } = options;
  const idFactory = useRef(options.idFactory ?? defaultId).current;
  const [origin, setOrigin] = useState<ScratchOrigin | null>(null);
  const [moves, setMoves] = useState<ScratchMove[]>([]);
  const [selectedIndex, setSelectedIndex] = useState<number | null>(null);
  const [promotion, setPromotion] = useState<{ from: string; to: string } | null>(null);
  const [announcement, setAnnouncement] = useState<ScratchAnnouncement | null>(null);
  const originRef = useRef(origin);
  const movesRef = useRef(moves);
  const selectedIndexRef = useRef(selectedIndex);
  const promotionRef = useRef(promotion);
  const sessionToken = useRef(0);
  const evaluationRuns = useRef(new Map<string, number>());
  const announcementSequence = useRef(0);

  originRef.current = origin;
  movesRef.current = moves;
  selectedIndexRef.current = selectedIndex;
  promotionRef.current = promotion;

  const replaceMoves = useCallback((next: ScratchMove[]) => {
    movesRef.current = next;
    setMoves(next);
  }, []);

  const replaceSelectedIndex = useCallback((next: number | null) => {
    selectedIndexRef.current = next;
    setSelectedIndex(next);
  }, []);

  const replacePromotion = useCallback((next: { from: string; to: string } | null) => {
    promotionRef.current = next;
    setPromotion(next);
  }, []);

  const announce = useCallback((message: string) => {
    announcementSequence.current += 1;
    setAnnouncement({ sequence: announcementSequence.current, message });
  }, []);

  useEffect(() => {
    sessionToken.current += 1;
    evaluationRuns.current.clear();
    originRef.current = null;
    movesRef.current = [];
    selectedIndexRef.current = null;
    promotionRef.current = null;
    setOrigin(null);
    setMoves([]);
    setSelectedIndex(null);
    setPromotion(null);
    setAnnouncement(null);
  }, [game.id, gamePly]);

  const updateEvaluation = useCallback((
    moveId: string,
    run: number,
    evaluation: ScratchMove["evaluation"],
  ): boolean => {
    if (evaluationRuns.current.get(moveId) !== run) return false;
    const index = movesRef.current.findIndex((move) => move.id === moveId);
    if (index < 0) return false;
    const next = movesRef.current.map((move, moveIndex) =>
      moveIndex === index ? { ...move, evaluation } : move,
    );
    replaceMoves(next);
    return true;
  }, [replaceMoves]);

  const runEvaluation = useCallback((
    move: ScratchMove,
    originSnapshot: ScratchOrigin,
    lineSnapshot: ScratchMove[],
    index: number,
    announceQueued: boolean,
  ) => {
    const token = sessionToken.current;
    const run = (evaluationRuns.current.get(move.id) ?? 0) + 1;
    evaluationRuns.current.set(move.id, run);
    if (announceQueued) {
      updateEvaluation(move.id, run, { status: "queued" });
      announce(`${move.san} exploration queued`);
    }

    void Promise.resolve().then(async () => {
      try {
        if (token !== sessionToken.current) return;
        if (!updateEvaluation(move.id, run, { status: "analyzing" })) return;
        announce(`${move.san} analysis started`);
        const childBoard = boardAt(game, originSnapshot, lineSnapshot, index);
        const evaluation = await evaluateScratchMove({
          parentFen: move.fenBefore,
          childFen: move.fenAfter,
          playedUci: move.uci,
          origin: originSnapshot,
          whiteRating: game.whiteRating,
          blackRating: game.blackRating,
          initialClock: game.initialClock,
          timeControl: game.timeControl,
          increment: game.increment,
          analyser,
          childBoard,
        });
        if (token !== sessionToken.current) return;
        if (updateEvaluation(move.id, run, { status: "ready", evaluation })) {
          announce(`${move.san} analysis ready`);
        }
      } catch (cause) {
        if (token !== sessionToken.current) return;
        if (updateEvaluation(move.id, run, {
          status: "failed",
          message: cause instanceof Error ? cause.message : String(cause),
        })) {
          announce(`${move.san} analysis failed`);
        }
      }
    });
  }, [analyser, announce, game, updateEvaluation]);

  const commitMove = useCallback((move: {
    from: string;
    to: string;
    promotion?: PromotionPiece;
  }) => {
    const originSnapshot = originRef.current ?? originAt(game, gamePly);
    const board = boardAt(
      game,
      originSnapshot,
      movesRef.current,
      selectedIndexRef.current,
    );
    const fenBefore = board.fen();
    let played;
    try {
      played = board.move(move);
    } catch {
      return;
    }
    if (!played) return;

    const retained = movesRef.current;
    const scratchMove: ScratchMove = {
      id: idFactory(),
      ply: (originSnapshot.anchorPly ?? 0) + retained.length + 1,
      moverIsWhite: played.color === "w",
      uci: `${played.from}${played.to}${played.promotion ?? ""}`,
      san: played.san,
      fenBefore,
      fenAfter: board.fen(),
      evaluation: { status: "queued" },
    };
    const next = [...retained, scratchMove];
    if (originRef.current === null) {
      originRef.current = originSnapshot;
      setOrigin(originSnapshot);
    }
    replaceMoves(next);
    replaceSelectedIndex(next.length - 1);
    replacePromotion(null);
    announce(`${scratchMove.san} exploration queued`);
    runEvaluation(scratchMove, originSnapshot, next, next.length - 1, false);
  }, [announce, game, gamePly, idFactory, replaceMoves, replacePromotion, replaceSelectedIndex, runEvaluation]);

  const play = useCallback((move: {
    from: string;
    to: string;
    promotion?: PromotionPiece;
  }) => {
    const originSnapshot = originRef.current ?? originAt(game, gamePly);
    const board = boardAt(game, originSnapshot, movesRef.current, selectedIndexRef.current);
    const matching = board.moves({ verbose: true }).filter(
      (candidate) => candidate.from === move.from && candidate.to === move.to,
    );
    if (matching.length === 0) return;
    if (matching.some((candidate) => candidate.promotion) && !move.promotion) {
      replacePromotion({ from: move.from, to: move.to });
      return;
    }
    const requestedUci = `${move.from}${move.to}${move.promotion ?? ""}`;
    const nextGameMove = originRef.current === null
      ? game.positions.find((position) => position.ply > (gamePly ?? 0))
      : undefined;
    if (
      onFollowGameMove &&
      nextGameMove &&
      requestedUci === nextGameMove.uci
    ) {
      replacePromotion(null);
      onFollowGameMove(nextGameMove.ply);
      return;
    }
    commitMove(move);
  }, [commitMove, game, gamePly, onFollowGameMove, replacePromotion]);

  const discard = useCallback(() => {
    const anchorPly = originRef.current?.anchorPly ?? gamePly;
    sessionToken.current += 1;
    evaluationRuns.current.clear();
    originRef.current = null;
    setOrigin(null);
    replaceMoves([]);
    replaceSelectedIndex(null);
    replacePromotion(null);
    announce(returnedToGame(anchorPly));
  }, [announce, gamePly, replaceMoves, replacePromotion, replaceSelectedIndex]);

  const select = useCallback((index: number) => {
    if (originRef.current === null) return;
    if (index < 0 || index >= movesRef.current.length) return;
    if (index < movesRef.current.length - 1) {
      for (const move of movesRef.current.slice(index + 1)) {
        evaluationRuns.current.delete(move.id);
      }
      replaceMoves(movesRef.current.slice(0, index + 1));
      announce("Later exploration moves removed");
    }
    replaceSelectedIndex(index);
    replacePromotion(null);
  }, [announce, replaceMoves, replacePromotion, replaceSelectedIndex]);

  const previous = useCallback(() => {
    const current = movesRef.current;
    if (current.length === 0) return;
    if (current.length === 1) {
      discard();
      return;
    }
    const removed = current[current.length - 1];
    evaluationRuns.current.delete(removed.id);
    const next = current.slice(0, -1);
    replaceMoves(next);
    replaceSelectedIndex(next.length - 1);
    replacePromotion(null);
    announce(`${removed.san} removed from exploration`);
  }, [announce, discard, replaceMoves, replacePromotion, replaceSelectedIndex]);

  const retry = useCallback((index: number) => {
    const move = movesRef.current[index];
    const originSnapshot = originRef.current;
    if (!move || !originSnapshot || move.evaluation.status !== "failed") return;
    runEvaluation(move, originSnapshot, movesRef.current.slice(), index, true);
  }, [runEvaluation]);

  const choosePromotion = useCallback((piece: PromotionPiece) => {
    const request = promotionRef.current;
    if (!request) return;
    play({ ...request, promotion: piece });
  }, [play]);

  const cancelPromotion = useCallback(() => replacePromotion(null), [replacePromotion]);

  const currentMove = selectedIndex === null ? null : moves[selectedIndex] ?? null;
  const currentFen = origin === null
    ? gameFen(game, gamePly)
    : currentMove?.fenAfter ?? origin.fen;

  return useMemo(() => ({
    active: origin !== null,
    origin,
    moves,
    selectedIndex,
    currentMove,
    currentFen,
    promotion,
    announcement,
    play,
    select,
    previous,
    retry,
    discard,
    choosePromotion,
    cancelPromotion,
  }), [
    announcement,
    cancelPromotion,
    choosePromotion,
    currentFen,
    currentMove,
    discard,
    moves,
    origin,
    play,
    previous,
    promotion,
    retry,
    select,
    selectedIndex,
  ]);
}
