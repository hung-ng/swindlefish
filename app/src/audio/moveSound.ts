type AudioWindow = Window & {
  webkitAudioContext?: typeof AudioContext;
};

let context: AudioContext | null = null;
let lastPlayedAt = -Infinity;

/** Audible but restrained; approved after the original 0.055 proved too quiet. */
export const MOVE_SOUND_PEAK_GAIN = 0.1;

/**
 * The shortest gap between two sounds.
 *
 * Autoplay runs at one ply per second, which is fine, but a held arrow key
 * repeats at the OS rate — around 30/sec — and the sound becomes a machine gun.
 * Navigation is never blocked by this; only the sound is dropped.
 */
export const MOVE_SOUND_MIN_INTERVAL_MS = 60;

/** What the position sounded like, in the order the checks have to be applied. */
export type MoveSoundKind = "move" | "capture" | "check" | "castle" | "end";

/**
 * Read the sound from SAN, which already encodes everything needed.
 *
 * Check wins over capture when a move is both: the check is the more urgent
 * fact, and layering the two sounds made a checking capture read as neither.
 */
export function soundKindFor(san: string, isFinalPly = false): MoveSoundKind {
  if (isFinalPly) return "end";
  if (san.includes("+") || san.includes("#")) return "check";
  if (san.startsWith("O-O")) return "castle";
  if (san.includes("x")) return "capture";
  return "move";
}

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

/**
 * The attack: ~12ms of decaying filtered noise.
 *
 * A bare oscillator cannot produce this, which is the whole reason the earlier
 * sound read as a synth blip rather than as a piece meeting a board. Wood on
 * wood is a broadband transient followed by a short resonant body; this is the
 * transient, and `body` below is the resonance.
 */
function transient(audio: AudioContext, start: number, gainScale: number): void {
  const frames = Math.ceil(audio.sampleRate * 0.012);
  const buffer = audio.createBuffer(1, frames, audio.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < frames; i += 1) {
    data[i] = (Math.random() * 2 - 1) * (1 - i / frames) ** 2;
  }

  const source = audio.createBufferSource();
  source.buffer = buffer;
  const band = audio.createBiquadFilter();
  band.type = "bandpass";
  band.frequency.value = 1800;
  band.Q.value = 0.7;
  const gain = audio.createGain();
  gain.gain.setValueAtTime(MOVE_SOUND_PEAK_GAIN * 0.9 * gainScale, start);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.03);

  source.connect(band).connect(gain).connect(audio.destination);
  source.start(start);
}

/**
 * The body: a short pitch drop under the transient.
 *
 * Starts at 320Hz rather than the original 165Hz because laptop speakers roll
 * off hard below about 200Hz, where the old sound spent all of its energy.
 */
function body(
  audio: AudioContext,
  start: number,
  from: number,
  to: number,
  gainScale: number,
): void {
  const oscillator = audio.createOscillator();
  const gain = audio.createGain();
  oscillator.type = "sine";
  oscillator.frequency.setValueAtTime(from, start);
  oscillator.frequency.exponentialRampToValueAtTime(to, start + 0.06);
  gain.gain.setValueAtTime(MOVE_SOUND_PEAK_GAIN * gainScale, start);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.07);
  oscillator.connect(gain).connect(audio.destination);
  oscillator.start(start);
  oscillator.stop(start + 0.07);
}

/** A short sine ping, used to mark check above the move's own sound. */
function ping(audio: AudioContext, start: number): void {
  const oscillator = audio.createOscillator();
  const gain = audio.createGain();
  oscillator.type = "sine";
  oscillator.frequency.setValueAtTime(880, start);
  gain.gain.setValueAtTime(MOVE_SOUND_PEAK_GAIN * 0.5, start);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + 0.09);
  oscillator.connect(gain).connect(audio.destination);
  oscillator.start(start);
  oscillator.stop(start + 0.09);
}

function click(audio: AudioContext, kind: MoveSoundKind): void {
  const start = audio.currentTime;

  switch (kind) {
    case "capture":
      // Two transients: the piece landing and the captured piece leaving. The
      // second is brighter and slightly later, which is what makes a capture
      // feel heavier than a quiet move without being louder.
      transient(audio, start, 1);
      body(audio, start, 300, 150, 1);
      transient(audio, start + 0.025, 0.7);
      break;
    case "check":
      transient(audio, start, 1);
      body(audio, start, 320, 180, 1);
      ping(audio, start + 0.02);
      break;
    case "castle":
      // Two clicks: king, then rook.
      transient(audio, start, 0.9);
      body(audio, start, 320, 190, 0.9);
      transient(audio, start + 0.07, 0.9);
      body(audio, start + 0.07, 320, 190, 0.9);
      break;
    case "end":
      // A two-note fall, so the end of the game is audibly terminal.
      body(audio, start, 300, 220, 1);
      body(audio, start + 0.11, 200, 140, 0.9);
      break;
    case "move":
    default:
      transient(audio, start, 1);
      body(audio, start, 320, 180, 1);
      break;
  }
}

/**
 * A short wooden click for review playback, shaped by what the move did.
 *
 * Sound is ornamental: browsers without Web Audio, blocked audio contexts, or
 * any construction failure leave move navigation completely unaffected. The
 * rate limit is enforced before the context is even touched, so a held arrow
 * key costs nothing.
 */
export function playMoveSound(kind: MoveSoundKind = "move"): void {
  try {
    const now = Date.now();
    if (now - lastPlayedAt < MOVE_SOUND_MIN_INTERVAL_MS) return;
    lastPlayedAt = now;

    const audio = audioContext();
    if (!audio) return;
    if (audio.state === "suspended") {
      void audio
        .resume()
        .then(() => click(audio, kind))
        .catch(() => {});
      return;
    }
    click(audio, kind);
  } catch {
    // Sound must never make navigation fail.
  }
}
