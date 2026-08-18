import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { MoveFrame } from "./review/timeline";
import { useMoveNavigationShortcuts } from "./useMoveNavigationShortcuts";
import { AUTOPLAY_INTERVAL_MS, useReviewPlayback } from "./useReviewPlayback";

function frame(ply: number, overrides: Partial<MoveFrame> = {}): MoveFrame {
  return {
    ply,
    san: "e4",
    uci: "e2e4",
    moverIsWhite: ply % 2 === 1,
    isReviewedPlayer: ply % 2 === 1,
    fenBefore: "",
    fenAfter: "",
    whiteClockBefore: null,
    blackClockBefore: null,
    whiteClockAfter: null,
    blackClockAfter: null,
    secondsSpent: null,
    scoreBefore: null,
    scoreAfter: null,
    engineBefore: null,
    engineAfter: null,
    cost: null,
    classification: null,
    k: null,
    candidateCount: null,
    narrowness: "pending",
    narrowNote: null,
    wasNarrowWin: false,
    threwNarrowWin: false,
    ...overrides,
  };
}

const FRAMES = [frame(1), frame(2), frame(3)];

function usePlaybackWithShortcuts(locked = false) {
  const playback = useReviewPlayback(FRAMES, { locked });
  useMoveNavigationShortcuts({
    first: playback.first,
    previous: playback.previous,
    next: playback.next,
    last: playback.last,
    togglePlay: playback.togglePlay,
    isPlaying: playback.isPlaying,
    canFirst: playback.canGoBack,
    canPrevious: playback.canGoBack,
    canNext: playback.canGoForward,
    canLast: playback.canGoForward,
    canPlay: playback.canGoForward || playback.isPlaying,
  });
  return playback;
}

describe("navigation bounds", () => {
  it("starts at the initial position", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES));
    expect(result.current.selectedPly).toBeNull();
    expect(result.current.canGoBack).toBe(false);
  });

  it("clamps at the end", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES));
    act(() => result.current.last());
    expect(result.current.selectedPly).toBe(3);
    act(() => result.current.next());
    expect(result.current.selectedPly).toBe(3);
    expect(result.current.canGoForward).toBe(false);
  });

  it("clamps at the start", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES));
    act(() => result.current.select(1));
    act(() => result.current.previous());
    expect(result.current.selectedPly).toBeNull();
    act(() => result.current.previous());
    expect(result.current.selectedPly).toBeNull();
  });

  it("blocks every navigation action while locked", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES, { locked: true }));
    act(() => {
      result.current.select(2);
      result.current.next();
      result.current.last();
      result.current.toNextNotable();
      result.current.togglePlay();
    });
    expect(result.current.selectedPly).toBeNull();
    expect(result.current.isPlaying).toBe(false);
    expect(result.current.canGoBack).toBe(false);
    expect(result.current.canGoForward).toBe(false);
    expect(result.current.canGoNextNotable).toBe(false);
    expect(result.current.canGoPreviousNotable).toBe(false);
    expect(result.current.locked).toBe(true);
  });

  it("returns to the initial position and stops autoplay when locked", () => {
    const { result, rerender } = renderHook(
      ({ locked }) => useReviewPlayback(FRAMES, { locked }),
      { initialProps: { locked: false } },
    );
    act(() => {
      result.current.select(2);
      result.current.togglePlay();
    });

    rerender({ locked: true });

    expect(result.current.selectedPly).toBeNull();
    expect(result.current.isPlaying).toBe(false);
  });
});

describe("autoplay", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("advances one ply per interval", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES));
    act(() => result.current.togglePlay());
    act(() => vi.advanceTimersByTime(AUTOPLAY_INTERVAL_MS));
    expect(result.current.selectedPly).toBe(1);
    act(() => vi.advanceTimersByTime(AUTOPLAY_INTERVAL_MS));
    expect(result.current.selectedPly).toBe(2);
  });

  it("stops at the end", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES));
    act(() => result.current.select(3));
    act(() => result.current.togglePlay());
    act(() => vi.advanceTimersByTime(AUTOPLAY_INTERVAL_MS * 3));
    expect(result.current.isPlaying).toBe(false);
    expect(result.current.selectedPly).toBe(3);
  });

  it("stops on manual navigation", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES));
    act(() => result.current.togglePlay());
    act(() => result.current.next());
    expect(result.current.isPlaying).toBe(false);
  });

  it("stops when the page becomes hidden", () => {
    const { result } = renderHook(() => useReviewPlayback(FRAMES));
    act(() => result.current.togglePlay());
    act(() => {
      Object.defineProperty(document, "visibilityState", {
        value: "hidden",
        configurable: true,
      });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(result.current.isPlaying).toBe(false);
  });

  it("stops when the game changes", () => {
    const { result, rerender } = renderHook(({ frames }) => useReviewPlayback(frames), {
      initialProps: { frames: FRAMES },
    });
    act(() => result.current.select(2));
    act(() => result.current.togglePlay());
    rerender({ frames: [frame(1), frame(2)] });
    expect(result.current.isPlaying).toBe(false);
  });
});

describe("keyboard", () => {
  it("advances on ArrowRight", () => {
    const { result } = renderHook(() => usePlaybackWithShortcuts());
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    });
    expect(result.current.selectedPly).toBe(1);
  });

  it("does not navigate with shortcuts while locked", () => {
    const { result } = renderHook(() => usePlaybackWithShortcuts(true));
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
    });
    expect(result.current.selectedPly).toBeNull();
  });

  it("ignores shortcuts while an input has focus", () => {
    // Plan 018 §4.4: shortcuts must not fire in an input, select, textarea, or
    // editable region — otherwise typing a username navigates the board.
    const input = document.createElement("input");
    document.body.appendChild(input);
    input.focus();
    const { result } = renderHook(() => usePlaybackWithShortcuts());
    act(() => {
      input.dispatchEvent(
        new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true }),
      );
    });
    expect(result.current.selectedPly).toBeNull();
    input.remove();
  });
});
