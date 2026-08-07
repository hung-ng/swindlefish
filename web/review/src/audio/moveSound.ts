type AudioWindow = Window & {
  webkitAudioContext?: typeof AudioContext;
};

let context: AudioContext | null = null;

/** Audible but restrained; approved after the original 0.055 proved too quiet. */
export const MOVE_SOUND_PEAK_GAIN = 0.1;

function audioContext(): AudioContext | null {
  const Constructor = window.AudioContext ?? (window as AudioWindow).webkitAudioContext;
  if (!Constructor) return null;
  context ??= new Constructor();
  return context;
}

/** Unlock autoplay audio while a real pointer/key gesture is active. */
export function unlockMoveSound(): void {
  try {
    const audio = audioContext();
    if (audio?.state === "suspended") void audio.resume().catch(() => {});
  } catch {
    // Sound is optional.
  }
}

function click(audio: AudioContext): void {
  const start = audio.currentTime;
  const oscillator = audio.createOscillator();
  const gain = audio.createGain();
  oscillator.type = "triangle";
  oscillator.frequency.setValueAtTime(165, start);
  oscillator.frequency.exponentialRampToValueAtTime(82, start + 0.045);
  gain.gain.setValueAtTime(MOVE_SOUND_PEAK_GAIN, start);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.05);
  oscillator.connect(gain).connect(audio.destination);
  oscillator.start(start);
  oscillator.stop(start + 0.05);
}

/**
 * A short, quiet wooden click for review playback.
 *
 * Sound is ornamental: browsers without Web Audio, blocked audio contexts, or
 * any construction failure leave move navigation completely unaffected.
 */
export function playMoveSound(): void {
  try {
    const audio = audioContext();
    if (!audio) return;
    if (audio.state === "suspended") {
      void audio
        .resume()
        .then(() => click(audio))
        .catch(() => {});
      return;
    }
    click(audio);
  } catch {
    // Sound must never make navigation fail.
  }
}
