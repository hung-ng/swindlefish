import type { GameEnding } from "../lichess/pgn";

export type PickerOutcome = {
  label: "Won" | "Lost" | "Draw" | "Unfinished";
  kind: "win" | "loss" | "draw" | "unfinished";
  method:
    | "Checkmate"
    | "Time"
    | "Resignation"
    | "Stalemate"
    | "Insufficient material"
    | "Repetition"
    | "50-move rule"
    | "Agreement"
    | "Time / material"
    | null;
};

/** Seconds-based source notation rendered in familiar chess-clock units. */
function baseMinutes(seconds: number): string {
  const minutes = Math.floor(seconds / 60);
  const remainder = seconds % 60;
  return remainder === 0
    ? String(minutes)
    : `${minutes}:${String(remainder).padStart(2, "0")}`;
}

/**
 * `600` -> `10+0`; `180+1` -> `3+1`; partial minutes retain their seconds.
 *
 * Correspondence is its own notation, not a clock: chess.com writes `1/86400`
 * for one move per day, which read as a raw "1/86400" in the picker because it
 * matched neither branch below.
 */
export function formatTimeControl(value: string | null): string {
  if (value === null) return "Unknown";

  const correspondence = /^1\/(\d+)$/.exec(value);
  if (correspondence) {
    const days = Number(correspondence[1]) / 86_400;
    if (!Number.isFinite(days) || days <= 0) return "Correspondence";
    return days === 1 ? "1 day/move" : `${Number(days.toFixed(2))} days/move`;
  }

  const match = /^(\d+)(?:\+(\d+))?$/.exec(value);
  if (!match) return value;
  const base = baseMinutes(Number(match[1]));
  return `${base}+${match[2] ?? "0"}`;
}

/** Compact result notation used beside the human outcome label. */
export function formatGameResult(result: string): string {
  return result === "1/2-1/2" ? "0.5-0.5" : result;
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

/**
 * When a game was played, as a reader would say it.
 *
 * Recent games get a relative phrase, because "2h ago" is what makes a list of
 * recent games scannable; anything past a week gets an absolute date, where
 * "37 days ago" would be less useful than "18 Nov". Both go through `Intl`, so
 * the wording and the field order follow the reader's locale rather than a
 * hardcoded English format.
 */
export function formatPlayedAt(playedAt: number | null, now: number): string | null {
  if (playedAt === null || !Number.isFinite(playedAt)) return null;

  const elapsed = now - playedAt;
  // A clock skewed slightly ahead of the source's would otherwise read "in 3
  // minutes"; anything genuinely in the future is not something to assert.
  if (elapsed < -DAY) return null;

  if (elapsed < DAY) {
    const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
    if (elapsed < HOUR) {
      return relative.format(-Math.max(1, Math.floor(elapsed / MINUTE)), "minute");
    }
    return relative.format(-Math.floor(elapsed / HOUR), "hour");
  }

  if (elapsed < 7 * DAY) {
    const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
    // `numeric: "auto"` is what turns -1 into "yesterday" rather than "1 day ago".
    return relative.format(-Math.floor(elapsed / DAY), "day");
  }

  const date = new Date(playedAt);
  const sameYear = new Date(now).getUTCFullYear() === date.getUTCFullYear();
  return new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "short",
    ...(sameYear ? {} : { year: "numeric" }),
  }).format(date);
}

/** A picker-sized result from the entered account's side. */
export function pickerOutcome(args: {
  ending: GameEnding;
  result: string;
  playerIsWhite: boolean;
}): PickerOutcome {
  const { ending, result, playerIsWhite } = args;
  if (result === "1/2-1/2") {
    const method =
      ending === "stalemate"
        ? "Stalemate"
        : ending === "insufficient-material"
          ? "Insufficient material"
          : ending === "repetition"
            ? "Repetition"
            : ending === "fifty-move"
              ? "50-move rule"
              : ending === "agreement"
                ? "Agreement"
                : ending === "timeout"
                  ? "Time / material"
                  : null;
    return { label: "Draw", kind: "draw", method };
  }
  if (result !== "1-0" && result !== "0-1") {
    return { label: "Unfinished", kind: "unfinished", method: null };
  }
  const won = (result === "1-0") === playerIsWhite;
  const method =
    ending === "checkmate"
      ? "Checkmate"
      : ending === "timeout"
        ? "Time"
        : ending === "resignation"
          ? "Resignation"
          : null;
  return won
    ? { label: "Won", kind: "win", method }
    : { label: "Lost", kind: "loss", method };
}
