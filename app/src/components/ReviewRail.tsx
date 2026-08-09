import { useId, useState, type KeyboardEvent } from "react";
import type { AccountReport } from "../review/report";
import type { MoveFrame } from "../review/timeline";
import type { ReviewedGame } from "../review/verdict";
import type { Playback } from "../useReviewPlayback";
import { GamePanel } from "./GamePanel";
import { MoveInsight } from "./MoveInsight";
import { MoveTable } from "./MoveTable";
import { NotableNavigator } from "./NotableNavigator";
import { ScoreTimeline } from "./ScoreTimeline";

type Tab = "moves" | "summary";

const TABS: Array<{ id: Tab; label: string }> = [
  { id: "moves", label: "Moves" },
  { id: "summary", label: "Summary" },
];

/**
 * Tab ownership for the right rail.
 *
 * Moves is the default; longer explanation and whole-game reporting live behind
 * tabs so they never displace navigation (018 §5).
 */
export function ReviewRail({
  frames,
  playback,
  report,
  game,
  whiteName,
  blackName,
  isComplete,
  progress,
}: {
  frames: MoveFrame[];
  playback: Playback;
  report: AccountReport | null;
  game: ReviewedGame | null;
  whiteName: string;
  blackName: string;
  isComplete: boolean;
  progress: { done: number; total: number } | null;
}) {
  const [tab, setTab] = useState<Tab>("moves");
  const baseId = useId();
  const selected = frames.find((frame) => frame.ply === playback.selectedPly) ?? null;
  const totalPositions = progress?.total ?? frames.length;

  /** Roving arrow-key movement between tabs, as the tab role requires. */
  const onTabKeyDown = (event: KeyboardEvent, index: number) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    // The workspace binds the same arrows to move navigation on `document`;
    // without this the board would step every time a tab is changed.
    event.stopPropagation();
    const delta = event.key === "ArrowRight" ? 1 : -1;
    const next = (index + delta + TABS.length) % TABS.length;
    setTab(TABS[next].id);
    document.getElementById(`${baseId}-tab-${TABS[next].id}`)?.focus();
  };

  return (
    <section className="review-rail" aria-label="Review">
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
            onClick={() => setTab(entry.id)}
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
        className="rail-panel"
      >
        {tab === "moves" ? (
          <>
            {playback.locked ? (
              <div className="analysis-lock-note">
                <strong>Analyzing game</strong>
                <span>
                  Move review unlocks when all {totalPositions} positions are ready.
                </span>
              </div>
            ) : (
              <MoveInsight
                frame={selected}
                moverName={
                  selected === null
                    ? null
                    : selected.moverIsWhite
                      ? whiteName
                      : blackName
                }
              />
            )}
            <MoveTable
              frames={frames}
              selectedPly={playback.selectedPly}
              onSelect={playback.select}
              locked={playback.locked}
            />
            <ScoreTimeline
              frames={frames}
              selectedPly={playback.selectedPly}
              onSelect={playback.select}
              locked={playback.locked}
            />
            <NotableNavigator playback={playback} />
          </>
        ) : null}
        {tab === "summary" ? (
          <GamePanel
            report={report}
            game={game}
            isComplete={isComplete && !playback.locked}
            progress={progress}
          />
        ) : null}
      </div>
    </section>
  );
}
