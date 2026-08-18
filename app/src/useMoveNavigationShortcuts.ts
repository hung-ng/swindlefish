import { useEffect, useRef } from "react";
import type { MoveNavigation } from "./components/MoveTransport";

function ignoresMoveShortcuts(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable) return true;
  if (["INPUT", "SELECT", "TEXTAREA"].includes(target.tagName)) return true;
  return target.closest('[role="dialog"]') !== null;
}

/** Route document-level move shortcuts through the navigation currently on screen. */
export function useMoveNavigationShortcuts(navigation: MoveNavigation): void {
  const navigationRef = useRef(navigation);
  navigationRef.current = navigation;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (ignoresMoveShortcuts(event.target)) return;
      const current = navigationRef.current;
      let action: (() => void) | null = null;
      switch (event.key) {
        case "Home":
          if (current.canFirst) action = current.first;
          break;
        case "ArrowLeft":
          if (current.canPrevious) action = current.previous;
          break;
        case " ":
          if (current.canPlay) action = current.togglePlay;
          break;
        case "ArrowRight":
          if (current.canNext) action = current.next;
          break;
        case "End":
          if (current.canLast) action = current.last;
          break;
        default:
          return;
      }
      if (!action) return;
      event.preventDefault();
      action();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);
}
