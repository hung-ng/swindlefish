import type { ParsedGame } from "./lichess/pgn";

/**
 * Which side the named player had. Usernames are case-insensitive, so the
 * comparison is folded; a non-match returns null instead of silently reviewing
 * White's moves as if they belonged to the user.
 */
export function playerSide(game: ParsedGame, username: string): "white" | "black" | null {
  const wanted = username.trim().toLowerCase();
  if (game.white.toLowerCase() === wanted) return "white";
  if (game.black.toLowerCase() === wanted) return "black";
  return null;
}
