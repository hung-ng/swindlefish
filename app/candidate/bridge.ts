import type { Candidate } from "../src/engine/stockfish";
import type { ParsedGame } from "../src/lichess/pgn";
import * as trial from "../src/model/movePrediction";
import type { PracticalInput } from "../src/model/winprob";
import { type Policy, refine } from "./calibration";

type Context = { history: string[]; stm: number; opp: number };
type Response = { id: number; policy?: Policy; error?: string };
type Job = { key: string; finish: () => void; timer: ReturnType<typeof setTimeout> };
const cache = new Map<string, Policy>();
const pending = new Map<number, Job>();
let worker: Worker | undefined;
let idle: ReturnType<typeof setTimeout> | undefined;
let serial = 0;
let disabled = false;

export function context(game: ParsedGame, index: number): Context | undefined {
  const pos = game.positions[index];
  if (!pos || game.sourceSite === "chesscom" || !game.clockTagged || index < 1) return;
  const stm = pos.stmIsWhite ? game.whiteRating : game.blackRating;
  const opp = pos.stmIsWhite ? game.blackRating : game.whiteRating;
  if (!stm || !opp || !Number.isFinite(stm) || !Number.isFinite(opp) || stm < 0 || opp < 0) return;
  const history = game.positions.slice(Math.max(0, index - 7), index + 1).map((p) => p.fen);
  return { history, stm, opp };
}

export function release() {
  clearTimeout(idle);
  worker?.terminate();
  worker = undefined;
  for (const job of pending.values()) {
    clearTimeout(job.timer);
    job.finish();
  }
  pending.clear();
}

function fallback(error: unknown) {
  console.warn("Maia-3 is unavailable. Keeping the trial predictions.", error);
  disabled = true;
  release();
}

function receive({ data }: MessageEvent<Response>) {
  const job = pending.get(data.id);
  if (!job) return;
  if (!data.policy || data.error) return fallback(data.error);
  cache.delete(job.key);
  if (cache.size >= 1024) cache.delete(cache.keys().next().value!);
  cache.set(job.key, data.policy);
  pending.delete(data.id);
  clearTimeout(job.timer);
  job.finish();
  if (!pending.size) idle = setTimeout(release, 60000);
}

export async function prefetch(x: Context) {
  const key = JSON.stringify(x);
  if (disabled) return;
  const hit = cache.get(key);
  if (hit) {
    // A review can read the opening again after its last search completes.
    cache.delete(key);
    cache.set(key, hit);
    return;
  }
  clearTimeout(idle);
  try {
    if (!worker) {
      const root = new URL(import.meta.env.BASE_URL, document.baseURI);
      worker = new Worker(new URL("maia/worker3.mjs", root), { type: "module" });
      worker.onmessage = receive;
      worker.onerror = (e) => fallback(e.message);
      worker.onmessageerror = () => fallback("Invalid Maia-3 reply");
    }
    const client = worker;
    const id = ++serial;
    await new Promise<void>((finish) => {
      const timer = setTimeout(() => fallback("Maia-3 timeout"), 15000);
      pending.set(id, { key, timer, finish });
      client.postMessage({ id, ...x });
    });
  } catch (error) {
    fallback(error);
  }
}

export function prefetchMovePolicy(game: ParsedGame, index: number) {
  const pos = game.positions[index];
  if (!pos) return;
  const rating = pos.stmIsWhite ? game.whiteRating : game.blackRating;
  const x = context(game, index);
  return Promise.all([trial.prefetchMovePolicy(pos.fen, rating), x && prefetch(x)]);
}

export function prediction(input: PracticalInput, lines: readonly Candidate[], x?: Context) {
  const base = trial.movePrediction(input, lines);
  if (!x || !base?.moves || input.fen !== x.history.at(-1) ||
      input.history?.stm_rating !== x.stm || input.history.opp_rating !== x.opp) return base;
  const policy = cache.get(JSON.stringify(x));
  return policy ? refine({ risk: base.risk, moves: base.moves }, lines, policy) : base;
}

export function movePrediction(
  input: PracticalInput, lines: readonly Candidate[], game: ParsedGame, index: number,
) {
  return prediction(input, lines, context(game, index));
}
