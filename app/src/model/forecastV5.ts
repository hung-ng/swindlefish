import { Chess, type Color, type Square } from "chess.js";
import { clockRiskV62, loadClockV62 } from "./clockV62";
import type { CurveVersion } from "./curve";
import type { HistoryFeatures } from "./featuresV4";
import { EVAL_CLAMP_CP } from "./features";
import { scoreBounds } from "./matingMaterial";
import { treesLogit, type TreeModel } from "./trees";
import type { PracticalInput } from "./winprob";

type Version = "v5" | "v6" | "v6.1";

export function hasMistakeRisk(curve: CurveVersion): curve is "v6" | "v6.1" {
  return curve === "v6" || curve === "v6.1";
}

export function hasOutcomes(curve: CurveVersion): curve is Version {
  return curve === "v5" || hasMistakeRisk(curve);
}

interface Calibration {
  score: number[];
  draw: number[];
  flag: number[];
  correction?: number[];
}

interface Bundle {
  score: TreeModel;
  draw: TreeModel;
  flag: TreeModel;
  opening: { intercept: number; coefficients: number[] };
  lichess: number[] | Calibration;
  chesscom: number[] | Calibration;
}

export interface Outcome {
  win: number;
  draw: number;
  loss: number;
  flag: number;
}

const shortClock = import.meta.env.VITE_SWINDLEFISH_CLOCK === "last3";
const models: Partial<Record<Version, Bundle>> = {};

export async function loadModelV5(): Promise<void> {
  models.v5 ??= (await import("./modelV5.json")).default as Bundle;
}

export async function loadModelV6(): Promise<void> {
  models.v6 ??= (await import("./modelV6.json")).default as Bundle;
}

export async function loadModelV61(): Promise<void> {
  models["v6.1"] ??= (await import("./modelV61.json")).default as Bundle;
  if (shortClock) {
    await loadClockV62().catch((error) => console.warn("Using the standard flag estimate.", error));
  }
}

function calibratedLogit(z: number, x: HistoryFeatures, params?: number[]) {
  if (!params) return z;
  const [middle, high, low, ownHigh, oppLow, time, board, bias] = params;
  const own = Math.max(0, Math.min(1, x.stm_clock / 15));
  const opp = Math.max(0, Math.min(1, x.opp_clock / 15));
  return (
    middle * Math.max(-1.5, Math.min(1.5, z)) +
    (high + ownHigh * own) * Math.max(0, z - 1.5) +
    (low + oppLow * opp) * Math.min(0, z + 1.5) +
    time * (own - opp) +
    board * (x.ev_cp / 400) +
    bias
  );
}

const value = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const geometryCache = new Map<string, HistoryFeatures>();

/** Geometric attacks include pinned pieces, matching python-chess. */
export function geometry(fen: string): HistoryFeatures {
  const cached = geometryCache.get(fen);
  if (cached) return cached;
  const b = new Chess(fen);
  const pieces = b
    .board()
    .flat()
    .filter((p) => p !== null);
  const facts: HistoryFeatures = {};
  for (const color of ["w", "b"] as const) {
    const opponent: Color = color === "w" ? "b" : "w";
    const key = color === b.turn() ? "us_" : "them_";
    let loose = 0,
      biggest = 0,
      attacked = 0,
      cheap = 0,
      passrank = 0;
    let ring = 0,
      shelter = 0;
    for (const p of pieces) {
      if (p.color !== color) continue;
      const rank = Number(p.square[1]);
      if (p.type === "k") {
        for (let r = Math.max(1, rank - 1); r <= Math.min(8, rank + 1); r++) {
          const file = p.square.charCodeAt(0);
          for (let f = Math.max(97, file - 1); f <= Math.min(104, file + 1); f++) {
            const sq = (String.fromCharCode(f) + r) as Square;
            if (sq === p.square) continue;
            if (b.isAttacked(sq, opponent)) ring++;
            const neighbor = b.get(sq);
            if (neighbor?.type === "p" && neighbor.color === color) shelter++;
          }
        }
        continue;
      }
      if (p.type === "p") passrank = Math.max(passrank, color === "w" ? rank - 1 : 8 - rank);
      const attackers = b.attackers(p.square, opponent);
      if (!attackers.length) continue;
      attacked++;
      const cost = value[p.type];
      if (!b.isAttacked(p.square, color)) {
        loose += cost;
        biggest = Math.max(biggest, cost);
      }
      if (
        attackers.some((sq) => {
          const other = value[b.get(sq)!.type];
          return other > 0 && other < cost;
        })
      )
        cheap += cost;
    }
    for (const [name, n] of Object.entries({
      loose,
      cheap,
      attacked,
      biggest,
      ring,
      shelter,
      passrank,
    })) {
      facts[key + name] = n;
    }
  }
  if (geometryCache.size >= 4096) geometryCache.clear();
  geometryCache.set(fen, facts);
  return facts;
}

const sigmoid = (z: number) => 1 / (1 + Math.exp(-z));

export function startingScore(
  white: number,
  black: number,
  base: number,
  increment: number,
  version: Version = "v5",
) {
  const model = models[version];
  if (!model) return 0.5;
  const {
    intercept,
    coefficients: [gap, speed, color],
  } = model.opening;
  const fast = Number(base + 40 * increment < 180);
  return sigmoid(intercept + ((white - black) / 400) * (gap + fast * speed) + color * fast);
}

export function raw(tree: TreeModel, x: HistoryFeatures) {
  return treesLogit(
    tree,
    tree.features.map((k) => {
      // A measured value can be NaN. An unknown feature means the export and app disagree.
      if (!Object.hasOwn(x, k)) throw new Error("Unknown tree feature " + k);
      return Math.fround(x[k]);
    }),
  );
}

export function v5Inputs(input: PracticalInput): HistoryFeatures | null {
  const h = input.history;
  if (!h || !Number.isFinite(h.stm_clock) || !Number.isFinite(h.opp_clock)) return null;
  return {
    ...h,
    level: (h.stm_rating + h.opp_rating) / 2,
    gap: h.stm_rating - h.opp_rating,
    ev_cp: Math.max(-EVAL_CLAMP_CP, Math.min(EVAL_CLAMP_CP, input.evalCp)),
    mate_sign: input.isMate ? Math.sign(input.evalCp) : 0,
    mate_moves: input.isMate ? (input.mateMoves ?? Number.NaN) : Number.NaN,
  };
}

/** The grade conditions on a played move. A board forecast also includes the chance of flagging. */
export function forecastOutcome(input: PracticalInput, live: boolean, version: Version = "v5") {
  const model = models[version];
  if (!model) return null;
  const x = v5Inputs(input);
  if (!x) return null;
  let z = raw(model.score, x);
  if (x.mate_sign) {
    const level = raw(model.score, {
      ...x,
      mate_sign: 0,
      mate_moves: Number.NaN,
      ev_cp: x.mate_sign * EVAL_CLAMP_CP,
    });
    z = x.mate_sign > 0 ? Math.max(level, z) : Math.min(level, z);
  }
  const phase = Math.min(1, x.ply / 100);
  const gap = (x.stm_rating - x.opp_rating) / 400;
  const c = model[input.site ?? "lichess"];
  const [early, late, openGap, endGap, fast, color] = Array.isArray(c) ? c : c.score;
  const baseLogit =
    z * (early * (1 - phase) + late * phase) +
    gap * (openGap * (1 - phase) + endGap * phase + fast * Number(x.base_seconds <= 120)) +
    color * (1 - 2 * (x.ply % 2));
  const score = sigmoid(calibratedLogit(baseLogit, x, Array.isArray(c) ? undefined : c.correction));
  const { lo, hi } =
    input.fen && input.side ? scoreBounds(input.fen, input.side) : { lo: 0, hi: 1 };
  const s = Math.max(lo, Math.min(hi, score));
  if (!live) return { score: s };
  const probability = (name: "flag" | "draw", features = x) => {
    const [slope, offset] = Array.isArray(c) ? [1, 0] : c[name];
    return sigmoid(slope * raw(model[name], features) + offset);
  };
  const flag =
    shortClock && version === "v6.1" && input.site === "lichess"
      ? clockRiskV62(x, (features) => probability("flag", features))
      : probability("flag");
  const cap = 2 * Math.min(s, 1 - s);
  const draw = lo || hi < 1 ? cap : Math.min(cap, probability("draw"));
  const win = Math.max(0, s - draw / 2) * (1 - flag);
  const d = draw * (1 - flag) + (lo ? flag : 0);
  return { score: win + d / 2, outcome: { win, draw: d, loss: Math.max(0, 1 - win - d), flag } };
}
