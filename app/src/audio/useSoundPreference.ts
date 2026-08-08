import { useCallback, useState } from "react";

/** Where the preference lives. Separate from the session blob, which is cleared. */
export const SOUND_KEY = "swindlefish-sound";

/**
 * Whether move sounds are on, remembered across visits.
 *
 * Defaults to on, except under `prefers-reduced-motion`, where a user asking for
 * a calmer interface is taken to mean the audible feedback too. Any stored value
 * wins over that default — an explicit choice is never second-guessed.
 *
 * Total by construction: storage that is full, disabled, or unreachable degrades
 * to an unremembered preference rather than an error.
 */
export function readSoundPreference(storage?: Storage): boolean {
  try {
    const store = storage ?? window.localStorage;
    const raw = store.getItem(SOUND_KEY);
    if (raw === "on") return true;
    if (raw === "off") return false;
    return !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  } catch {
    return true;
  }
}

export function useSoundPreference(): [boolean, () => void] {
  const [enabled, setEnabled] = useState(readSoundPreference);

  const toggle = useCallback(() => {
    setEnabled((current) => {
      const next = !current;
      try {
        window.localStorage.setItem(SOUND_KEY, next ? "on" : "off");
      } catch {
        // The preference still applies to this session; only persistence is lost.
      }
      return next;
    });
  }, []);

  return [enabled, toggle];
}
