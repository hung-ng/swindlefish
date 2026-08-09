import { useMemo, useState } from "react";
import { playMoveSound, soundKindFor } from "../audio/moveSound";
import { useMoveSound } from "../audio/useMoveSound";
import { useSoundPreference } from "../audio/useSoundPreference";
import type { ParsedGame } from "../lichess/pgn";
import { pickerOutcome, type PickerOutcome } from "../review/gameMeta";
import type { AccountReport } from "../review/report";
import { buildTimeline } from "../review/timeline";
import type { ReviewedGame } from "../review/verdict";
import { useReviewPlayback } from "../useReviewPlayback";
import { BoardPane } from "./BoardPane";
import { EVEN } from "./DivergenceBar";
import { EvaluationRail, EvaluationReadings } from "./EvaluationRail";
import { GameToolbar } from "./GameToolbar";
import { MoveTransport } from "./MoveTransport";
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
  onBack: () => void;
  onHome?: () => void;
  homeHref?: string;
}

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
  report,
  orientation,
  isComplete,
  progress,
  onBack,
  onHome = onBack,
  homeHref,
}: ReviewWorkspaceProps) {
  const [flipped, setFlipped] = useState(false);
  const playerIsWhite = orientation === "white";

  const frames = useMemo(
    () => buildTimeline({ game, playerIsWhite, reviewed }),
    [game, playerIsWhite, reviewed],
  );

  // Progress remains non-null for the complete engine run. That is the honest
  // gate for move review; `isComplete` has the narrower reporting meaning that
  // every reviewed-player move is graded and can become true earlier.
  const reviewLocked = progress !== null;
  const playback = useReviewPlayback(frames, { locked: reviewLocked });
  const [soundOn, toggleSound] = useSoundPreference();
  const selected = frames.find((frame) => frame.ply === playback.selectedPly) ?? null;

  const isFinalPly =
    selected !== null && selected.ply === frames[frames.length - 1]?.ply;
  useMoveSound(
    playback.selectedPly,
    playMoveSound,
    selected === null ? "move" : soundKindFor(selected.san, isFinalPly),
    !soundOn,
  );

  // The reviewed player sits at the bottom by default; flipping swaps that.
  const boardOrientation: "white" | "black" = flipped
    ? playerIsWhite
      ? "black"
      : "white"
    : orientation;

  // Displayed state: after the selected move, or the initial position.
  const displayedFen = selected?.fenAfter ?? game.positions[0]?.fen ?? "";
  const whiteClock = selected?.whiteClockAfter ?? game.initialClock;
  const blackClock = selected?.blackClockAfter ?? game.initialClock;

  // The starting position is even, not unknown — a bar that begins blank reads
  // as broken. Everything after it, including the decided outcome of a
  // finished game, is already stated on the frame (see `buildTimeline`).
  const scoreAfter = playback.selectedPly === null ? EVEN : (selected?.scoreAfter ?? null);
  const engineAfter =
    playback.selectedPly === null ? EVEN : (selected?.engineAfter ?? null);

  // The bar fills from the bottom edge of the board, so both readings have to be
  // stated for whoever is sitting at that edge — not for the reviewed player.
  // Flipping puts the opponent at the bottom, and a reading left in the reviewed
  // player's terms would then grow the wrong way (022 §1.1).
  const bottomIsReviewed = boardOrientation === orientation;
  const forBottom = (score: number | null): number | null =>
    score === null ? null : bottomIsReviewed ? score : 1 - score;

  const practical = forBottom(scoreAfter);
  const engine = forBottom(engineAfter);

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
        isAnalyzing={reviewLocked}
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
            <BoardPane frame={selected} orientation={boardOrientation} />
          </div>
          {strip(top === "white" ? "black" : "white")}
        </div>
        <div className="board-footer">
          <EvaluationReadings
            practical={practical}
            engine={engine}
            bottomSide={boardOrientation}
          />
          <MoveTransport playback={playback} />
        </div>
      </div>

      <ReviewRail
        frames={frames}
        playback={playback}
        report={report}
        game={reviewed}
        whiteName={game.white}
        blackName={game.black}
        isComplete={isComplete}
        progress={progress}
      />
    </main>
  );
}
