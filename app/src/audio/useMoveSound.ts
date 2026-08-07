import { useEffect, useRef } from "react";
import { playMoveSound, unlockMoveSound } from "./moveSound";

/** Play once when a new non-starting ply becomes the displayed position. */
export function useMoveSound(
  ply: number | null,
  play: () => void = playMoveSound,
): void {
  const previous = useRef<number | null>(null);

  useEffect(() => {
    document.addEventListener("pointerdown", unlockMoveSound, { once: true });
    document.addEventListener("keydown", unlockMoveSound, { once: true });
    return () => {
      document.removeEventListener("pointerdown", unlockMoveSound);
      document.removeEventListener("keydown", unlockMoveSound);
    };
  }, []);

  useEffect(() => {
    const changed = ply !== null && ply !== previous.current;
    previous.current = ply;
    if (changed) play();
  }, [play, ply]);
}
