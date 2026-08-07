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

/** `600` -> `10+0`; `180+1` -> `3+1`; partial minutes retain their seconds. */
export function formatTimeControl(value: string | null): string {
  if (value === null) return "Unknown";
  const match = /^(\d+)(?:\+(\d+))?$/.exec(value);
  if (!match) return value;
  const base = baseMinutes(Number(match[1]));
  return `${base}+${match[2] ?? "0"}`;
}

/** Compact result notation used beside the human outcome label. */
export function formatGameResult(result: string): string {
  return result === "1/2-1/2" ? "0.5-0.5" : result;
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
