import { hasOutcomes } from "../model/forecastV5";
import { ACTIVE_CURVE } from "../model/curve";
import { useEffect, useMemo, useState } from "react";
import { playMoveSound, soundKindFor } from "../audio/moveSound";
import { useMoveSound } from "../audio/useMoveSound";
import { useSoundPreference } from "../audio/useSoundPreference";
import { withDisplayClocks } from "../displayClocks";
import type { ParsedGame } from "../lichess/pgn";
import { annotationFor } from "../review/classification";
import { pickerOutcome, type PickerOutcome } from "../review/gameMeta";
import type { AccountReport } from "../review/report";
import { buildTimeline } from "../review/timeline";
import type { ReviewedGame } from "../review/verdict";
import { useReviewPlayback } from "../useReviewPlayback";
import { useMoveNavigationShortcuts } from "../useMoveNavigationShortcuts";
import type { AnalysisServices } from "../useReview";
import { useScratchAnalysis } from "../useScratchAnalysis";
import { BoardPane } from "./BoardPane";
import { engineBarScore, EVEN } from "./DivergenceBar";
import { EvaluationRail, EvaluationReadings } from "./EvaluationRail";
import { GameToolbar } from "./GameToolbar";
import { MoveTransport, type MoveNavigation } from "./MoveTransport";
import { PromotionChooser } from "./PromotionChooser";
import { PlayerStrip } from "./PlayerStrip";
import { ReviewRail } from "./ReviewRail";

interface ReviewWorkspaceProps {
  game: ParsedGame;
  reviewed: ReviewedGame | null;
  report: AccountReport | null;
  orientation: "white" | "black";
  isComplete: boolean;
  progress: { done: number; total: number } | null;
  site: "lichess" | "chesscom";
  analysisServices?: AnalysisServices;
  onBack: () => void;
  onHome?: () => void;
  homeHref?: string;
  trustBoardEventsForTesting?: boolean;
}

const FALLBACK_ANALYSIS: AnalysisServices = {
  analyse: async () => {
    throw new Error("Interactive analysis is unavailable");
  },
};

/**
 * The desktop review workspace.
 *
 * At 1280x720 and wider this occupies 100dvh and the page itself does not
 * scroll; the only routine scrolling region is the move table (018 §4). The
 * board is sized from the remaining viewport height, which is why the toolbar
 * and transport are fixed-height rows in the grid rather than content-sized.
 */
export function ReviewWorkspace({
  game,
  reviewed,
  orientation,
  isComplete,
  progress,
  analysisServices = FALLBACK_ANALYSIS,
  onBack,
  onHome = onBack,
  homeHref,
  trustBoardEventsForTesting = false,
}: ReviewWorkspaceProps) {
  const [flipped, setFlipped] = useState(false);
  const playerIsWhite = orientation === "white";

  const displayGame = useMemo(() => withDisplayClocks(game), [game]);
  const frames = useMemo(
    () => buildTimeline({ game: displayGame, playerIsWhite, reviewed }),
    [displayGame, playerIsWhite, reviewed],
  );

  // Progress remains non-null for the complete engine run. That is the honest
  // gate for move review; `isComplete` has the narrower reporting meaning that
  // every reviewed-player move is graded and can become true earlier.
  const isAnalyzing = progress !== null;
  const playback = useReviewPlayback(frames, { locked: isAnalyzing });
  const scratch = useScratchAnalysis({
    game,
    gamePly: playback.selectedPly,
    analyser: { analyse: analysisServices.analyse },
    onFollowGameMove: playback.select,
  });
  const [soundOn, toggleSound] = useSoundPreference();
  const selected = frames.find((frame) => frame.ply === playback.selectedPly) ?? null;

  useEffect(() => {
    if (isAnalyzing && scratch.active) scratch.discard();
  }, [isAnalyzing, scratch.active, scratch.discard]);

  const isFinalPly = !scratch.active &&
    selected !== null && selected.ply === frames[frames.length - 1]?.ply;
  const soundPositionKey = scratch.currentMove
    ? `scratch:${scratch.currentMove.id}`
    : playback.selectedPly === null
      ? null
      : `game:${playback.selectedPly}`;
  useMoveSound(
    soundPositionKey,
    playMoveSound,
    scratch.currentMove
      ? soundKindFor(scratch.currentMove.san)
      : selected === null
        ? "move"
        : soundKindFor(selected.san, isFinalPly),
    !soundOn,
  );

  // The reviewed player sits at the bottom by default; flipping swaps that.
  const boardOrientation: "white" | "black" = flipped
    ? playerIsWhite
      ? "black"
      : "white"
    : orientation;

  // Displayed state: after the selected move, or the initial position.
  const inScratch = scratch.active;
  const displayedFen = inScratch
    ? scratch.currentFen
    : selected?.fenAfter ?? game.positions[0]?.fen ?? "";
  const scratchOriginFrame = scratch.origin?.anchorPly == null
    ? null
    : frames.find((frame) => frame.ply === scratch.origin?.anchorPly) ?? null;
  const clockFrame = inScratch ? scratchOriginFrame : selected;
  const whiteClock = clockFrame
    ? clockFrame.whiteClockAfter
    : game.positions[0]?.whiteClock ?? game.initialClock;
  const blackClock = clockFrame
    ? clockFrame.blackClockAfter
    : game.positions[0]?.blackClock ?? game.initialClock;

  const pregame = hasOutcomes(ACTIVE_CURVE) ? frames[0]?.scoreBefore ?? EVEN : EVEN;
  const scratchReady =
    scratch.currentMove?.evaluation.status === "ready"
      ? scratch.currentMove.evaluation.evaluation
      : null;
  const scratchMoverIsWhite = scratch.currentMove?.moverIsWhite ?? true;
  const scratchAsReviewed = (score: number | null): number | null =>
    score === null
      ? null
      : scratchMoverIsWhite === playerIsWhite
        ? score
        : 1 - score;
  const scoreAfter = scratch.currentMove
    ? scratchAsReviewed(scratchReady?.scoreAfter ?? null)
    : playback.selectedPly === null
      ? pregame
      : (selected?.scoreAfter ?? null);
  const scratchEngine = scratchReady
    ? scratchReady.terminal
      ? scratchReady.scoreAfter
      : engineBarScore(-(scratchReady.afterCandidates[0]?.evalCp ?? 0))
    : null;
  const engineAfter = scratch.currentMove
    ? scratchAsReviewed(scratchEngine)
    : playback.selectedPly === null
      ? EVEN
      : (selected?.engineAfter ?? null);

  // The bar fills from the bottom edge of the board, so both readings have to be
  // stated for whoever is sitting at that edge — not for the reviewed player.
  // Flipping puts the opponent at the bottom, and a reading left in the reviewed
  // player's terms would then grow the wrong way (022 §1.1).
  const bottomIsReviewed = boardOrientation === orientation;
  const forBottom = (score: number | null): number | null =>
    score === null ? null : bottomIsReviewed ? score : 1 - score;

  const practical = forBottom(scoreAfter);
  const engine = forBottom(engineAfter);

  const selectGamePly = (ply: number | null) => {
    if (isAnalyzing) return;
    if (scratch.active) scratch.discard();
    playback.select(ply);
  };

  const gameNavigation: MoveNavigation = {
    first: () => selectGamePly(null),
    previous: () => {
      const current = playback.selectedPly === null
        ? -1
        : frames.findIndex((frame) => frame.ply === playback.selectedPly);
      selectGamePly(current <= 0 ? null : frames[current - 1].ply);
    },
    next: () => {
      const current = playback.selectedPly === null
        ? -1
        : frames.findIndex((frame) => frame.ply === playback.selectedPly);
      selectGamePly(frames[Math.min(frames.length - 1, current + 1)]?.ply ?? null);
    },
    last: () => selectGamePly(frames[frames.length - 1]?.ply ?? null),
    togglePlay: playback.togglePlay,
    isPlaying: playback.isPlaying,
    canFirst: playback.canGoBack,
    canPrevious: playback.canGoBack,
    canNext: playback.canGoForward,
    canLast: playback.canGoForward,
    canPlay: playback.canGoForward || playback.isPlaying,
  };
  const scratchNavigation: MoveNavigation = {
    first: scratch.discard,
    previous: scratch.previous,
    next: () => {},
    last: () => {},
    togglePlay: () => {},
    isPlaying: false,
    canFirst: scratch.active,
    canPrevious: scratch.active,
    canNext: false,
    canLast: false,
    canPlay: false,
  };
  const activeNavigation = inScratch ? scratchNavigation : gameNavigation;
  useMoveNavigationShortcuts(activeNavigation);

  const displayedClassification = scratch.currentMove
    ? scratch.currentMove.evaluation.status === "ready"
      ? scratch.currentMove.evaluation.evaluation.classification
      : null
    : selected?.classification ?? null;
  const displayedUci = scratch.currentMove?.uci ?? selected?.uci ?? null;
  const visibleAnnotation = annotationFor(displayedClassification);
  const boardAnnotation = displayedUci && visibleAnnotation
    ? { square: displayedUci.slice(2, 4), ...visibleAnnotation }
    : undefined;
  const scratchOriginLabel = scratch.origin?.anchorPly === null
    ? "game start"
    : scratchOriginFrame
      ? `${Math.ceil(scratchOriginFrame.ply / 2)}${scratchOriginFrame.moverIsWhite ? "." : "..."} ${scratchOriginFrame.san}`
      : `move ${Math.ceil((scratch.origin?.anchorPly ?? 0) / 2)}`;
  const returnToGame = () => {
    const anchorPly = scratch.origin?.anchorPly ?? playback.selectedPly;
    scratch.discard();
    playback.select(anchorPly);
    window.requestAnimationFrame(() => {
      const target = anchorPly === null
        ? document.querySelector<HTMLElement>("#review-board")
        : document.querySelector<HTMLButtonElement>(`[data-game-ply="${anchorPly}"]`);
      target?.focus();
    });
  };

  const top = boardOrientation === "white" ? "black" : "white";
  // Read through `pickerOutcome` rather than re-deriving from `game.result`, so
  // the workspace and the picker cannot disagree about how a game finished. The
  // method — Checkmate, Resignation, Time — was already computed there and was
  // simply never asked for here, which is why the board view showed only "Won".
  const chipFor = (side: "white" | "black"): PickerOutcome | null => {
    if (!isFinalPly) return null;
    const outcome = pickerOutcome({
      ending: game.ending,
      result: game.result,
      playerIsWhite: side === "white",
    });
    return outcome.kind === "unfinished" ? null : outcome;
  };

  const strip = (side: "white" | "black") => (
    <PlayerStrip
      name={side === "white" ? game.white : game.black}
      rating={side === "white" ? game.whiteRating : game.blackRating}
      clock={side === "white" ? whiteClock : blackClock}
      isWhite={side === "white"}
      fen={displayedFen}
      resultChip={chipFor(side)}
    />
  );

  return (
    <main className="review-workspace">
      <a className="skip-link" href="#review-board">
        Skip to board
      </a>
      <GameToolbar
        white={game.white}
        black={game.black}
        timeControl={game.timeControl}
        progress={progress}
        isAnalyzing={isAnalyzing}
        soundOn={soundOn}
        onToggleSound={toggleSound}
        onFlip={() => setFlipped((value) => !value)}
        onBack={onBack}
        onHome={onHome}
        homeHref={homeHref}
      />

      <div id="review-board" className="workspace-board" tabIndex={-1}>
        {/*
          The rail sits beside the board and spans its full height, so it is a
          sibling of the stacked strips-and-board column rather than a sibling of
          the board alone — that is what lets it match the board's height exactly
          (022 §1.4).
        */}
        <div className="board-stack">
          {strip(top)}
          {/*
            The rail is a sibling of the board itself, not of the whole stack, so
            it spans exactly the board's height the way both reference clients
            size theirs — bar and board share a top edge (022 §1.4).
          */}
          <div className="board-and-rail">
            <EvaluationRail
              practical={practical}
              engine={engine}
              bottomSide={boardOrientation}
            />
            <BoardPane
              frame={selected}
              orientation={boardOrientation}
              fen={displayedFen}
              lastMove={
                scratch.currentMove
                  ? [scratch.currentMove.uci.slice(0, 2), scratch.currentMove.uci.slice(2, 4)]
                  : undefined
              }
              annotation={boardAnnotation}
              trustEventsForTesting={trustBoardEventsForTesting}
              onMoveRequest={isAnalyzing
                ? undefined
                : (move) => {
                    if (playback.isPlaying) playback.togglePlay();
                    scratch.play(move);
                  }}
            />
          </div>
          {strip(top === "white" ? "black" : "white")}
        </div>
        <div className="board-footer">
          <EvaluationReadings
            practical={practical}
            engine={engine}
            bottomSide={boardOrientation}
          />
          <MoveTransport navigation={activeNavigation} disabled={isAnalyzing} />
        </div>
      </div>

      <ReviewRail
        archiveRatings={game.archiveRatings}
        incompleteClocks={game.clockTagged === false && game.initialClock !== null}
        frames={frames}
        playback={playback}
        game={reviewed}
        whiteName={game.white}
        blackName={game.black}
        isComplete={isComplete}
        progress={progress}
        scratch={scratch}
        scratchOriginLabel={scratchOriginLabel}
        onSelectGamePly={selectGamePly}
        onReturnToGame={returnToGame}
      />
      <p className="visually-hidden" role="status" aria-live="polite">
        {scratch.announcement ? (
          <span key={scratch.announcement.sequence}>{scratch.announcement.message}</span>
        ) : null}
      </p>
      {!isAnalyzing && scratch.promotion ? (
        <PromotionChooser
          request={scratch.promotion}
          color={displayedFen.split(" ")[1] === "b" ? "black" : "white"}
          onChoose={scratch.choosePromotion}
          onCancel={scratch.cancelPromotion}
        />
      ) : null}
    </main>
  );
}
