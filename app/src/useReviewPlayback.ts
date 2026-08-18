import { useCallback, useEffect, useRef, useState } from "react";
import { nextNotable, previousNotable } from "./review/notable";
import type { MoveFrame } from "./review/timeline";

/** Plan 018 §4.4: one ply per second, with no speed selector in this unit of work. */
export const AUTOPLAY_INTERVAL_MS = 1000;

export interface Playback {
  /** Null means the initial position, before any move. */
  selectedPly: number | null;
  select: (ply: number | null) => void;
  first: () => void;
  previous: () => void;
  next: () => void;
  last: () => void;
  toNextNotable: () => void;
  toPreviousNotable: () => void;
  isPlaying: boolean;
  togglePlay: () => void;
  canGoBack: boolean;
  canGoForward: boolean;
  canGoNextNotable: boolean;
  canGoPreviousNotable: boolean;
  /** True while the engine is still producing the final review. */
  locked: boolean;
}

interface PlaybackOptions {
  locked?: boolean;
}

/**
 * Selected state, navigation, and autoplay for the workspace.
 *
 * Split from `useReview` (018 §6), which keeps import and the asynchronous engine
 * lifecycle. Every navigation mechanism — move row, transport, timeline, shortcut,
 * notable control — funnels through `select`, so they cannot disagree about what
 * is displayed.
 *
 * `selectedPly` of null is the initial position, before any move: a real state the
 * user can navigate to, distinct from "nothing selected yet".
 */
export function useReviewPlayback(
  frames: MoveFrame[],
  { locked = false }: PlaybackOptions = {},
): Playback {
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [isPlaying, setIsPlaying] = useState(false);

  const lastPly = frames.length > 0 ? frames[frames.length - 1].ply : null;

  // Switching games must not leave autoplay running over the new game's frames.
  // Keyed on shape rather than array identity: grades arriving mid-analysis
  // replace the array every few seconds without changing which game it is.
  const gameKey = frames.length > 0 ? `${frames.length}:${frames[0]?.fenBefore}` : "";
  const previousKey = useRef(gameKey);
  useEffect(() => {
    if (previousKey.current === gameKey) return;
    previousKey.current = gameKey;
    setSelectedPly(null);
    setIsPlaying(false);
  }, [gameKey]);

  const select = useCallback(
    (ply: number | null) => {
      if (locked) return;
      setSelectedPly(ply);
    },
    [locked],
  );

  /** Manual navigation stops autoplay — otherwise the board fights the user. */
  const manual = useCallback(
    (ply: number | null) => {
      if (locked) return;
      setIsPlaying(false);
      setSelectedPly(ply);
    },
    [locked],
  );

  const indexOf = useCallback(
    (ply: number | null): number => frames.findIndex((frame) => frame.ply === ply),
    [frames],
  );

  const step = useCallback(
    (delta: number): number | null => {
      if (frames.length === 0) return null;
      const current = selectedPly === null ? -1 : indexOf(selectedPly);
      const target = current + delta;
      if (target < 0) return null;
      if (target >= frames.length) return frames[frames.length - 1].ply;
      return frames[target].ply;
    },
    [frames, indexOf, selectedPly],
  );

  const first = useCallback(() => manual(null), [manual]);
  const last = useCallback(() => manual(lastPly), [manual, lastPly]);
  const previous = useCallback(() => manual(step(-1)), [manual, step]);
  const next = useCallback(() => manual(step(1)), [manual, step]);

  const toNextNotable = useCallback(() => {
    if (locked) return;
    const target = nextNotable(frames, selectedPly);
    if (target !== null) manual(target);
  }, [frames, locked, manual, selectedPly]);

  const toPreviousNotable = useCallback(() => {
    if (locked) return;
    const target = previousNotable(frames, selectedPly);
    if (target !== null) manual(target);
  }, [frames, locked, manual, selectedPly]);

  const togglePlay = useCallback(() => {
    if (locked) return;
    setIsPlaying((playing) => !playing);
  }, [locked]);

  // The lock is a state boundary, not only a disabled treatment. If analysis
  // restarts while this hook is mounted, no provisional frame may remain on
  // the board and autoplay must stop immediately.
  useEffect(() => {
    if (!locked) return;
    setSelectedPly(null);
    setIsPlaying(false);
  }, [locked]);

  // Autoplay. Advances without going through `manual`, which would stop it.
  useEffect(() => {
    if (!isPlaying || locked) return undefined;
    const timer = setInterval(() => {
      setSelectedPly((current) => {
        const index = current === null ? -1 : frames.findIndex((f) => f.ply === current);
        const target = index + 1;
        if (target >= frames.length) {
          setIsPlaying(false);
          return current;
        }
        return frames[target].ply;
      });
    }, AUTOPLAY_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [frames, isPlaying, locked]);

  // A hidden page should not keep stepping a board nobody is watching.
  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === "hidden") setIsPlaying(false);
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  const canGoNextNotable =
    !locked && nextNotable(frames, selectedPly) !== null;
  const canGoPreviousNotable =
    !locked &&
    selectedPly !== null &&
    previousNotable(frames, selectedPly) !== null;

  return {
    selectedPly,
    select,
    first,
    previous,
    next,
    last,
    toNextNotable,
    toPreviousNotable,
    isPlaying,
    togglePlay,
    canGoBack: !locked && selectedPly !== null,
    canGoForward: !locked && lastPly !== null && selectedPly !== lastPly,
    canGoNextNotable,
    canGoPreviousNotable,
    locked,
  };
}
