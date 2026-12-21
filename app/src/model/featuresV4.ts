/**
 * History features for the v4 curve. Port of `winprob/history.py:game_rows`,
 * pinned to Python by `goldensV4.json`.
 *
 * Every value at ply `i` reads only what is known when that position is shown:
 * moves `0..i-1` with their evals and clock readings, the position itself, and the
 * headers. Nothing from move `i` onward.
 *
 * Clocks follow the Python extractor, not `GamePosition.whiteClock`: the mover's
 * clock at ply `i` is their own reading after move `i-2` (their starting clock
 * before their first move), and the opponent's is their reading after move `i-1`.
 * The two agree on every ply that has its tags, and this way the features cannot
 * drift from the data they were fitted on.
 *
 * The eval-dependent inputs (`ev_cp`, `mate_sign`, `mate_moves`, `v34_logit`) are
 * not built here: `practicalScore` derives them from the eval it is asked about, so
 * grading can swap in the after-move eval while every history value stays fixed.
 */
import { Chess } from "chess.js";
import type { GamePosition } from "../lichess/pgn";
import { EVAL_CLAMP_CP } from "./features";

const EVAL_HISTORY_LAGS = [1, 2, 4, 8] as const;
const EVAL_WINDOW = 10;
const PACE_RECENT_MOVES = 3;
const CLOCK_TREND_MOVES = 5;
const FAST_MOVE_SECONDS = 1;
const FAST_MOVE_WINDOW = 5;

export interface HistoryGame {
  positions: readonly GamePosition[];
  /** Eval of state `s` (the position before move `s`), mover's point of view. */
  evalAt: (state: number) => number | null;
  baseSeconds: number;
  increment: number;
  whiteRating: number;
  blackRating: number;
}

/** Every v4 input except the eval-dependent four, keyed by Python feature name. */
export type HistoryFeatures = Record<string, number>;

function clampEval(cp: number): number {
  return Math.min(EVAL_CLAMP_CP, Math.max(-EVAL_CLAMP_CP, cp));
}

/** Piece counts [P, N, B, R, Q] for White and Black from a FEN's board field. */
export function materialCounts(fen: string): { white: number[]; black: number[] } {
  const white = [0, 0, 0, 0, 0];
  const black = [0, 0, 0, 0, 0];
  const order = "pnbrq";
  for (const ch of fen.split(" ")[0]) {
    const k = order.indexOf(ch.toLowerCase());
    if (k < 0) continue;
    if (ch === ch.toUpperCase()) white[k] += 1;
    else black[k] += 1;
  }
  return { white, black };
}

/**
 * Legal-move count and check for a FEN, cached: the review pipeline reassembles
 * after every completed search, and these are the only costly history inputs.
 */
const boardCache = new Map<string, { legal: number; check: number }>();
const BOARD_CACHE_LIMIT = 4096;

export function boardFacts(fen: string): { legal: number; check: number } {
  const cached = boardCache.get(fen);
  if (cached) return cached;
  const board = new Chess(fen);
  const facts = { legal: board.moves().length, check: board.inCheck() ? 1 : 0 };
  if (boardCache.size >= BOARD_CACHE_LIMIT) boardCache.clear();
  boardCache.set(fen, facts);
  return facts;
}

function materialTotal(fen: string): number {
  const { white, black } = materialCounts(fen);
  return white.reduce((a, b) => a + b, 0) + black.reduce((a, b) => a + b, 0);
}

/** The mover's own `%clk` reading after move `j`, or null when the tag was absent. */
function clockAfter(positions: readonly GamePosition[], j: number): number | null {
  const p = positions[j];
  return p.stmIsWhite ? p.whiteClockAfter : p.blackClockAfter;
}

function mean(values: number[]): number {
  return values.reduce((a, b) => a + b, 0) / values.length;
}

function std(values: number[]): number {
  const m = mean(values);
  return Math.sqrt(values.reduce((a, v) => a + (v - m) * (v - m), 0) / values.length);
}

/** History features at ply `i` (`1 <= i <= positions.length`). */
export function historyFeatures(game: HistoryGame, i: number): HistoryFeatures {
  const { positions, baseSeconds: base, increment } = game;
  const white = !positions[i - 1].stmIsWhite;
  const fen = positions[i - 1].fenAfter;
  const nan = Number.NaN;

  const reading = (j: number): number => clockAfter(positions, j) ?? nan;
  const start = (j: number) =>
    (j % 2 === 0 ? positions[0].whiteClock : positions[0].blackClock) ?? base;
  const ownClockBefore = (j: number): number => (j >= 2 ? reading(j - 2) : start(j));
  const spent = (j: number): number => Math.max(0, ownClockBefore(j) - reading(j) + increment);

  const stmClock = ownClockBefore(i);
  const oppClock = reading(i - 1);

  const own: number[] = [];
  for (let j = i - 2; j >= 0; j -= 2) own.push(j);
  const opp: number[] = [];
  for (let j = i - 1; j >= 0; j -= 2) opp.push(j);
  const ownSpent = own.slice(0, PACE_RECENT_MOVES).map(spent);
  const oppSpent = opp.slice(0, PACE_RECENT_MOVES).map(spent);

  const f: HistoryFeatures = {
    stm_rating: white ? game.whiteRating : game.blackRating,
    opp_rating: white ? game.blackRating : game.whiteRating,
    stm_clock: stmClock,
    opp_clock: oppClock,
    base_seconds: base,
    increment,
    ply: i,
    stm_last_spent: ownSpent.length ? ownSpent[0] : nan,
    stm_recent_spent: ownSpent.length ? mean(ownSpent) : nan,
    stm_mean_spent: own.length
      ? Math.max(0, start(i) + increment * own.length - stmClock) / own.length
      : nan,
    opp_last_spent: oppSpent[0],
    opp_recent_spent: mean(oppSpent),
    stm_clock_drain:
      own.length > CLOCK_TREND_MOVES
        ? (reading(own[CLOCK_TREND_MOVES]) - stmClock) / CLOCK_TREND_MOVES
        : nan,
  };

  // Eval of state s in the current mover's point of view; state 0 is never read,
  // matching the extractor, where the initial position carries no eval.
  const evalStm = (s: number): number => {
    if (s < 1) return nan;
    const e = game.evalAt(s);
    if (e === null) return nan;
    const sameMover = (i - s) % 2 === 0;
    return clampEval(sameMover ? e : -e);
  };
  for (const lag of EVAL_HISTORY_LAGS) f[`ev_lag${lag}`] = evalStm(i - lag);
  const window: number[] = [];
  for (let s = Math.max(1, i - EVAL_WINDOW); s < i; s += 1) {
    const v = evalStm(s);
    if (!Number.isNaN(v)) window.push(v);
  }
  f.ev_max10 = window.length ? Math.max(...window) : nan;
  f.ev_min10 = window.length ? Math.min(...window) : nan;
  f.ev_std10 = window.length >= 2 ? std(window) : nan;
  let maxDrop = nan;
  for (let k = 0; k + 1 < window.length; k += 1) {
    const d = window[k] - window[k + 1];
    if (Number.isNaN(maxDrop) || d > maxDrop) maxDrop = d;
  }
  f.ev_max_drop10 = maxDrop;

  const { white: wc, black: bc } = materialCounts(fen);
  const [stmCounts, oppCounts] = white ? [wc, bc] : [bc, wc];
  ["pawns", "knights", "bishops", "rooks", "queens"].forEach((name, k) => {
    f[`stm_${name}`] = stmCounts[k];
    f[`opp_${name}`] = oppCounts[k];
  });
  const here = boardFacts(fen);
  f.stm_legal_moves = here.legal;
  f.in_check = here.check;
  f.opp_legal_moves = boardFacts(positions[i - 1].fen).legal;

  const ownFast = own.slice(0, FAST_MOVE_WINDOW).map(spent);
  const oppFast = opp.slice(0, FAST_MOVE_WINDOW).map(spent);
  f.stm_fast_moves5 = ownFast.filter((v) => v <= FAST_MOVE_SECONDS).length;
  f.opp_fast_moves5 = oppFast.filter((v) => v <= FAST_MOVE_SECONDS).length;
  const totalClock = stmClock + oppClock;
  f.clock_share = totalClock > 0 ? stmClock / totalClock : 0.5;

  let since = i;
  for (let j = i - 1; j >= 0; j -= 1) {
    if (materialTotal(positions[j].fenAfter) < materialTotal(positions[j].fen)) {
      since = i - (j + 1);
      break;
    }
  }
  f.plies_since_capture = since;
  return f;
}
