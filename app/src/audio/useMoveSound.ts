import { useEffect, useRef } from "react";
import { playMoveSound, unlockMoveSound, type MoveSoundKind } from "./moveSound";

/**
 * Play once when a new non-starting ply becomes the displayed position.
 *
 * `kind` describes the move that produced the position — capture, check, castle,
 * or the end of the game — so navigation can be heard without watching the
 * board. `muted` short-circuits before any audio work happens.
 */
export function useMoveSound(
  positionKey: string | number | null,
  play: (kind: MoveSoundKind) => void = playMoveSound,
  kind: MoveSoundKind = "move",
  muted = false,
): void {
  const previous = useRef<string | number | null>(null);
  // Read through a ref so a change of `kind` alone never triggers the effect:
  // the sound belongs to the arrival of a new ply, not to a re-render.
  const currentKind = useRef(kind);
  currentKind.current = kind;

  useEffect(() => {
    document.addEventListener("pointerdown", unlockMoveSound, { once: true });
    document.addEventListener("keydown", unlockMoveSound, { once: true });
    return () => {
      document.removeEventListener("pointerdown", unlockMoveSound);
      document.removeEventListener("keydown", unlockMoveSound);
    };
  }, []);

  useEffect(() => {
    const changed = positionKey !== null && positionKey !== previous.current;
    previous.current = positionKey;
    if (changed && !muted) play(currentKind.current);
  }, [muted, play, positionKey]);
}
