import { Chess, type Square } from "chess.js";
import type { Candidate } from "../engine/stockfish";
import { USE_NNUE } from "../engine/evaluator";
import { MULTI_PV } from "../engine/uci";
import type { PracticalInput } from "./winprob";
import type { HistoryFeatures } from "./featuresV4";
import type { TreeModel } from "./trees";
import { predictionKey, riskFromWeights } from "./predictionContext";
import { geometry, raw } from "./forecastV5";

interface RiskModel {
  policy: TreeModel;
  risk: TreeModel;
  calibration: number[];
}

let model: RiskModel | null = null;
const cache = new Map<string, number>();

export async function loadMistakeModel() {
  model ??= USE_NNUE
    ? ((await import("./modelMistakeNNUE.json")).default as RiskModel)
    : ((await import("./modelMistake.json")).default as RiskModel);
}

const pieces = { p: 1, n: 2, b: 3, r: 4, q: 5, k: 6 };
const worth = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const sigmoid = (z: number) => 1 / (1 + Math.exp(-z));
const clamp = (cp: number) => Math.max(-1000, Math.min(1000, cp));
const value = (cp: number) => sigmoid(0.00368208 * clamp(cp));
const file = (sq: Square) => sq.charCodeAt(0) - 97;
const rank = (sq: Square) => Number(sq[1]) - 1;
const distance = (a: Square, b: Square) =>
  Math.max(Math.abs(file(a) - file(b)), Math.abs(rank(a) - rank(b)));

/** Inputs come only from the position about to be played and its candidate search. */
export function mistakeRisk(
  input: PracticalInput,
  candidates: readonly Candidate[],
): number | undefined {
  const { fen, history: h } = input;
  if (!model || !fen || !h) return;
  const key = predictionKey(fen, h, candidates);
  if (!key) return;
  const cached = cache.get(key);
  if (cached !== undefined) return cached;
  const board = new Chess(fen);
  const us = board.turn();
  const them = us === "w" ? "b" : "w";
  const legal = board.moves({ verbose: true });
  if (candidates.length !== Math.min(MULTI_PV, legal.length)) return;
  const all = board.board().flat();
  const king = all.find((p) => p?.color === them && p.type === "k")!.square;
  const best = Math.max(...candidates.map((c) => c.evalCp));
  const loss = candidates.map((c) => value(best) - value(c.evalCp));
  const shared = {
    best: clamp(best),
    ply: h.ply,
    legal: legal.length,
    stm_rating: h.stm_rating,
    in_check: Number(board.inCheck()),
    second_drop: loss[1],
  };
  const choices: HistoryFeatures[] = [];
  const odds: number[] = [];
  for (const [i, c] of candidates.entries()) {
    const m = legal.find((move) => move.lan === c.uci);
    if (!m) return;
    const { from, to } = m;
    const danger = Number(board.isAttacked(to, them));
    const threatened = Number(board.isAttacked(from, them));
    const row = {
      ...shared,
      piece: pieces[m.piece],
      capture: m.captured ? worth[m.captured] : 0,
      castle: Number(m.isKingsideCastle() || m.isQueensideCastle()),
      check: Number(/[+#]$/.test(m.san)),
      promotion: Number(Boolean(m.promotion)),
      threatened,
      defended: Number(board.attackers(to, us).some((sq) => sq !== from)),
      danger,
      escape: threatened * (1 - danger),
      distance: distance(from, to),
      king_distance: distance(to, king),
      advance: (rank(to) - rank(from)) * (us === "w" ? 1 : -1),
      centrality: Math.abs(2 * file(to) - 7) + Math.abs(2 * rank(to) - 7),
      rank: i + 1,
      loss: loss[i],
      cp_loss: Math.min(2000, best - c.evalCp),
    };
    choices.push(row);
    odds.push(sigmoid(raw(model.policy, row)));
  }
  const safe = loss.filter((d) => d <= 0.05).length;
  const context = {
    ...geometry(fen),
    ...shared,
    stm_clock: h.stm_clock,
    opp_clock: h.opp_clock,
    opp_rating: h.opp_rating,
    base_seconds: h.base_seconds,
    increment: h.increment,
    safe_count: safe,
    safe_fraction: safe / choices.length,
    fifth_drop: loss[Math.min(loss.length - 1, 4)],
    queen_on_board: Number(all.some((p) => p?.type === "q")),
    giving_check: choices.filter((c) => c.check).length,
    can_capture: choices.filter((c) => c.capture > 0).length,
    best_capture: choices[0].capture,
    best_check: choices[0].check,
    best_threatened: choices[0].threatened,
  };
  const p = riskFromWeights(context, loss, odds, model.risk, model.calibration);
  if (cache.size >= 1024) cache.clear();
  cache.set(key, p);
  return p;
}
