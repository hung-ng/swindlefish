import { USE_NNUE } from "./evaluator";
import { SEARCH_DEPTH } from "./uci";

/**
 * Engine build and search settings, as cache identity.
 *
 * Separate the experimental depth-11 searches from the depth-12 results.
 * The candidate width can vary within a review, so cacheKey adds it per call.
 */
export const ENGINE_CACHE_SCHEMA = 3;
const evaluator = USE_NNUE ? "nnue-5af11540bbfe" : "classical";
export const ENGINE_ID = `sf16-${evaluator}/d${SEARCH_DEPTH}/schema${ENGINE_CACHE_SCHEMA}`;

/** Stockfish uses the halfmove clock in both evaluation and draw detection. */
export function normaliseFen(fen: string): string {
  const fields = fen.trim().split(/\s+/);
  return fields.slice(0, 5).join(" ");
}

/** Storage key for one search: engine identity, width, and position. */
export function cacheKey(fen: string, multipv: number, threads = 1): string {
  return `${ENGINE_ID}/t${threads}/mpv${multipv}/${normaliseFen(fen)}`;
}
