import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { completedGameSummary } from "../review/gameSummary";
import { selectMoments } from "../review/moments";
import type { ParsedGame } from "../lichess/pgn";
import type { MoveFrame } from "../review/timeline";
import type { ReviewedGame } from "../review/verdict";
import type { Playback } from "../useReviewPlayback";
import type { ScratchAnalysis } from "../useScratchAnalysis";
import { GamePanel } from "./GamePanel";
import { MomentsPanel } from "./MomentsPanel";
import { insightFromFrame, insightFromScratch, MoveInsight } from "./MoveInsight";
import { MoveTable } from "./MoveTable";
import { NotableNavigator } from "./NotableNavigator";
import { ScratchMoveTable } from "./ScratchMoveTable";

type Tab = "moments" | "moves" | "game";

const TABS: Array<{ id: Tab; label: string }> = [
  { id: "moments", label: "Moments" },
  { id: "moves", label: "Moves" },
  { id: "game", label: "Game" },
];

/**
 * Tab ownership for the right rail.
 *
 * Moves is the default; longer explanation and whole-game reporting live behind
 * tabs so they never displace navigation (018 §5).
 */
export function ReviewRail({
  frames,
  archiveRatings,
  incompleteClocks,
  playback,
  game,
  whiteName,
  blackName,
  isComplete,
  progress,
  scratch,
  scratchOriginLabel = "game start",
  onSelectGamePly,
  onReturnToGame,
}: {
  frames: MoveFrame[];
  archiveRatings?: ParsedGame["archiveRatings"];
  incompleteClocks?: boolean;
  playback: Playback;
  game: ReviewedGame | null;
  whiteName: string;
  blackName: string;
  isComplete: boolean;
  progress: { done: number; total: number } | null;
  scratch?: ScratchAnalysis;
  scratchOriginLabel?: string;
  onSelectGamePly?: (ply: number | null) => void;
  onReturnToGame?: () => void;
}) {
  const [tab, setTab] = useState<Tab>(() => isComplete ? "moments" : "moves");
  const baseId = useId();
  const userSelectedTab = useRef(false);
  const wasComplete = useRef(isComplete);
  const focusMovesHeading = useRef(false);
  const movesHeading = useRef<HTMLHeadingElement>(null);
  const selected = frames.find((frame) => frame.ply === playback.selectedPly) ?? null;
  const totalPositions = progress?.total ?? frames.length;
  const displayedMove = scratch?.currentMove ?? null;
  const currentInsight = displayedMove
    ? insightFromScratch(
        displayedMove,
        displayedMove.moverIsWhite ? whiteName : blackName,
      )
    : selected
      ? insightFromFrame(
          selected,
          selected.moverIsWhite ? whiteName : blackName,
        )
      : null;
  const wholeGameReady = isComplete &&
    progress === null &&
    frames.length > 0 &&
    frames.every((frame) => frame.scoreAfter !== null && frame.engineAfter !== null);
  const summary = useMemo(
    () => wholeGameReady && game ? completedGameSummary({ game, frames }) : null,
    [frames, game, wholeGameReady],
  );
  const moments = useMemo(() => {
    if (tab !== "moments") return [];
    return summary?.moments ?? selectMoments({ game, frames });
  }, [tab, summary, game, frames]);

  useEffect(() => {
    if (
      !wasComplete.current &&
      isComplete &&
      !userSelectedTab.current &&
      !scratch?.active
    ) {
      setTab("moments");
    }
    wasComplete.current = isComplete;
  }, [isComplete, scratch?.active]);

  useEffect(() => {
    if (tab === "moves" && focusMovesHeading.current) {
      focusMovesHeading.current = false;
      movesHeading.current?.focus();
    }
  }, [tab]);

  const chooseTab = (next: Tab) => {
    userSelectedTab.current = true;
    setTab(next);
  };

  /** Roving arrow-key movement between tabs, as the tab role requires. */
  const onTabKeyDown = (event: KeyboardEvent, index: number) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    // The workspace binds the same arrows to move navigation on `document`;
    // without this the board would step every time a tab is changed.
    event.stopPropagation();
    const delta = event.key === "ArrowRight" ? 1 : -1;
    const next = (index + delta + TABS.length) % TABS.length;
    chooseTab(TABS[next].id);
    document.getElementById(`${baseId}-tab-${TABS[next].id}`)?.focus();
  };

  return (
    <section
      className={`review-rail${scratch?.active ? " is-exploring" : ""}`}
      aria-label="Review"
    >
      <div role="tablist" aria-label="Review sections" className="rail-tabs">
        {TABS.map((entry, index) => (
          <button
            key={entry.id}
            id={`${baseId}-tab-${entry.id}`}
            type="button"
            role="tab"
            className={tab === entry.id ? "rail-tab is-selected" : "rail-tab"}
            aria-selected={tab === entry.id}
            aria-controls={`${baseId}-panel-${entry.id}`}
            tabIndex={tab === entry.id ? 0 : -1}
            onClick={() => chooseTab(entry.id)}
            onKeyDown={(event) => onTabKeyDown(event, index)}
          >
            {entry.label}
          </button>
        ))}
      </div>

      <div
        id={`${baseId}-panel-${tab}`}
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-${tab}`}
        className={tab === "moves" ? "rail-panel moves-panel" : "rail-panel"}
      >
        {tab === "moments" ? (
          <MomentsPanel
            moments={moments}
            locked={playback.locked}
            onSelect={(ply) => {
              userSelectedTab.current = true;
              focusMovesHeading.current = true;
              setTab("moves");
              (onSelectGamePly ?? playback.select)(ply);
            }}
          />
        ) : null}
        {tab === "moves" ? (
          <>
            <h2 ref={movesHeading} tabIndex={-1} className="visually-hidden">
              Move review
            </h2>
            {playback.locked ? (
              <div className="analysis-lock-note">
                <strong>Analyzing game</strong>
                <span>
                  Move review unlocks when all {totalPositions} positions are ready.
                </span>
              </div>
            ) : (
              <MoveInsight data={currentInsight} archiveRatings={archiveRatings} />
            )}
            <MoveTable
              frames={frames}
              selectedPly={playback.selectedPly}
              onSelect={(ply) => (onSelectGamePly ?? playback.select)(ply)}
              locked={playback.locked}
              exploration={scratch && scratch.moves.length > 0
                ? {
                    anchorPly: scratch.origin?.anchorPly ?? null,
                    content: (
                      <ScratchMoveTable
                        originLabel={scratchOriginLabel}
                        moves={scratch.moves}
                        selectedIndex={scratch.selectedIndex}
                        onSelect={scratch.select}
                        onRetry={scratch.retry}
                      />
                    ),
                  }
                : undefined}
            />
            {scratch?.active ? (
              <div className="scratch-return-dock">
                <button
                  type="button"
                  onClick={onReturnToGame ?? scratch.discard}
                >
                  Return to game
                </button>
              </div>
            ) : (
              <NotableNavigator playback={playback} />
            )}
          </>
        ) : null}
        {tab === "game" ? (
          <GamePanel
            summary={summary}
            incompleteClocks={incompleteClocks}
            isComplete={wholeGameReady}
            progress={progress}
            onSelectMoment={(ply) => {
              userSelectedTab.current = true;
              setTab("moments");
              (onSelectGamePly ?? playback.select)(ply);
            }}
          />
        ) : null}
      </div>
    </section>
  );
}
