import { SEARCH_DEPTH } from "./uci";

/**
 * Engine build and search settings, as cache identity.
 *
 * Depth belongs here rather than in the value: the narrowness thresholds in plan
 * 013 §3b were measured at depth 12 / multipv 20, so an entry searched at any
 * other depth is not interchangeable with one searched at these. Changing
 * `SEARCH_DEPTH` therefore orphans every stored entry automatically, which is
 * the intended behaviour — a silent mix of depths would detach `k` from its
 * evidence.
 *
 * MultiPV is not folded in here because it varies per call; `cacheKey` adds it.
 */
export const ENGINE_CACHE_SCHEMA = 2;
export const ENGINE_ID = `sf16-nnue/d${SEARCH_DEPTH}/schema${ENGINE_CACHE_SCHEMA}`;

/**
 * A FEN reduced to the fields that identify the position.
 *
 * The halfmove clock and fullmove number are dropped. Two games reaching the
 * same position by different move orders, or at different move numbers, produce
 * identical play from here — and openings repeat heavily across one player's
 * games, which is the whole reason this cache pays. Keeping the counters would
 * miss every one of those.
 *
 * Everything else is kept. Side to move, castling rights and the en passant
 * target each change the legal moves, so collapsing them would serve a result
 * from a different position.
 *
 * Note the deliberate limit: the halfmove clock feeds the fifty-move rule, so
 * two positions merged here can differ in a drawn-by-rule sense. At depth 12
 * that is not reachable from a normal review position, and the alternative is
 * losing every transposition.
 */
export function normaliseFen(fen: string): string {
  const fields = fen.trim().split(/\s+/);
  return fields.slice(0, 4).join(" ");
}

/** Storage key for one search: engine identity, width, and position. */
export function cacheKey(fen: string, multipv: number): string {
  return `${ENGINE_ID}/mpv${multipv}/${normaliseFen(fen)}`;
}
