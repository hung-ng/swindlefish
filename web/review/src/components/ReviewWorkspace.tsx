import { practicalScore } from "@swindlefish/shared";
import { useMemo, useState } from "react";
import type { ParsedGame } from "../lichess/pgn";
import type { AccountReport } from "../review/report";
import { buildTimeline } from "../review/timeline";
import type { ReviewedGame } from "../review/verdict";
import { useReviewPlayback } from "../useReviewPlayback";
import { BoardPane } from "./BoardPane";
import { engineBarScore } from "./DivergenceBar";
import { EvaluationRail } from "./EvaluationRail";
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
}: ReviewWorkspaceProps) {
  const [flipped, setFlipped] = useState(false);
  const playerIsWhite = orientation === "white";

  const frames = useMemo(
    () => buildTimeline({ game, playerIsWhite, reviewed }),
    [game, playerIsWhite, reviewed],
  );

  const playback = useReviewPlayback(frames);
  const selected = frames.find((frame) => frame.ply === playback.selectedPly) ?? null;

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

  // Both readings normalized to the reviewed player, whoever is to move. The
  // model states them from the mover's side, so an opponent row is flipped —
  // score is the reviewed player's, cost is the mover's (018 §7).
  const graded = reviewed?.positions.find((p) => p.ply === playback.selectedPly) ?? null;
  const rawPractical = graded ? practicalScore(graded.input) : null;
  const rawEngine = graded ? engineBarScore(graded.input.evalCp) : null;
  const moverIsReviewed = selected?.isReviewedPlayer ?? true;
  const asReviewed = (score: number | null): number | null =>
    score === null ? null : moverIsReviewed ? score : 1 - score;

  const top = boardOrientation === "white" ? "black" : "white";
  const strip = (side: "white" | "black") => (
    <PlayerStrip
      name={side === "white" ? game.white : game.black}
      rating={side === "white" ? game.whiteRating : game.blackRating}
      clock={side === "white" ? whiteClock : blackClock}
      isWhite={side === "white"}
      fen={displayedFen}
    />
  );

  return (
    <div className="review-workspace">
      <GameToolbar
        white={game.white}
        black={game.black}
        timeControl={game.timeControl}
        progress={progress}
        isComplete={isComplete}
        onFlip={() => setFlipped((value) => !value)}
        onBack={onBack}
      />

      <div className="workspace-board">
        {strip(top)}
        <div className="board-and-rail">
          <EvaluationRail
            practical={asReviewed(rawPractical)}
            engine={asReviewed(rawEngine)}
          />
          <BoardPane frame={selected} orientation={boardOrientation} />
        </div>
        {strip(top === "white" ? "black" : "white")}
        <MoveTransport playback={playback} />
      </div>

      <ReviewRail
        frames={frames}
        playback={playback}
        report={report}
        game={reviewed}
        isComplete={isComplete}
        progress={progress}
      />
    </div>
  );
}
