import { EnginePool, type Candidate } from "../src/engine/stockfish";
import { ENGINE_ID } from "../src/engine/cacheKey";
import { USE_NNUE } from "../src/engine/evaluator";
import { parsePgn } from "../src/lichess/pgn";
import { loadModelV6, forecastOutcome } from "../src/model/forecastV5";
import { loadModelV4, prepareCurve, practicalScore } from "../src/model/winprob";
import { reviewGameLazily } from "../src/review/lazy";
import type { ReviewedGame } from "../src/review/verdict";

type Job = { id: string; pgn: string; white: boolean; plies: number };
const status = document.querySelector("output")!;
const send = async (value: unknown) => {
  const r = await fetch("/record", { method: "POST", body: JSON.stringify(value) });
  if (!r.ok) throw new Error("Record refused: " + r.status);
};
function snapshot(review: ReviewedGame, final = false) {
  return review.positions.map((p) => {
    const x = p.input;
    const q = practicalScore(x, "v6.1");
    if (q !== p.graded.scoreBefore) throw new Error("Unexpected model");
    const live = forecastOutcome(x, true, "v6.1");
    return {
      ply: p.ply,
      own: p.isReviewedPlayer,
      white: p.moverIsWhite,
      cp: x.evalCp,
      stm: x.stmClock,
      opp: x.oppClock,
      played: p.graded.scoreBefore,
      v2: practicalScore(x, "v2"),
      v4: practicalScore(x, "v4"),
      v6: practicalScore(x, "v6"),
      live6: forecastOutcome(x, true, "v6")?.score,
      live: live?.score,
      flag: live?.outcome?.flag,
      risk: p.mistakeRisk,
      cost: p.graded.cost,
      label: final ? p.classification?.label : undefined,
      narrow: final ? p.wasNarrowWin : undefined,
      moves: final ? p.likelyMoves : undefined,
    };
  });
}
async function recorded(game: ReturnType<typeof parsePgn>, id: string) {
  let response;
  for (;;) {
    response = await fetch("/source/" + id);
    if (response.status !== 202) break;
    await new Promise((resolve) => setTimeout(resolve, 5000));
  }
  if (!response.ok) throw new Error("Missing recorded searches");
  const record = (await response.json()) as {
    engine: string;
    candidates: [string, number, number | null][][];
  };
  if (record.engine !== ENGINE_ID) throw new Error("Mismatched search settings");
  const fens = [...game.positions.map((p) => p.fen), game.positions.at(-1)!.fenAfter];
  return new Map(
    fens.map((fen, index) => [
      fen,
      record.candidates[index].map(([uci, evalCp, dist], j) => ({
        uci,
        evalCp,
        rank: j + 1,
        pv: [uci],
        isMate: dist !== null,
        mateMoves: dist ?? undefined,
      })),
    ]),
  );
}
// Compare a real browser worker with the native searches before using their results.
async function verifyWorker(
  worker: EnginePool,
  game: ReturnType<typeof parsePgn>,
  job: Job,
  records: Map<string, Candidate[]>,
) {
  const checks = [];
  for (const width of [1, 20]) {
    const matching = game.positions.filter((p) => (p.stmIsWhite === job.white) === (width === 20));
    const fen = matching[Math.floor(matching.length / 2)].fen;
    const expected = records.get(fen)!;
    const actual = await worker.analyse(fen, width);
    if (
      actual.length !== expected.length ||
      actual.some((c, i) => {
        const e = expected[i];
        return (
          c.rank !== e.rank ||
          c.uci !== e.uci ||
          c.evalCp !== e.evalCp ||
          c.mateMoves !== e.mateMoves
        );
      })
    )
      throw new Error("Worker mismatch in " + job.id);
    checks.push(actual.length);
  }
  return checks;
}

async function gameRun(
  pool: EnginePool | null,
  job: Job,
  concurrency: number,
  worker?: EnginePool,
) {
  const game = parsePgn(job.pgn);
  if (!game.clockTagged || game.positions.length !== job.plies)
    throw new Error("PGN mismatch " + job.id);
  const records = pool ? null : await recorded(game, job.id);
  const verified = worker && records ? await verifyWorker(worker, game, job, records) : undefined;
  const started = performance.now();
  const steps: unknown[] = [];
  const searches: { width: number; ms: number; moves: unknown[] }[] = [];
  const saved = new Map<string, Candidate[]>();
  let failed = "";
  let first: number | undefined;
  const analyser = {
    async analyse(fen: string, width = 20) {
      const t = performance.now();
      try {
        const result = pool ? await pool.analyse(fen, width) : records!.get(fen)!;
        saved.set(fen, result);
        searches.push({
          width,
          ms: performance.now() - t,
          moves: result.map((c) => [c.uci, c.evalCp, c.mateMoves ?? null]),
        });
        return result;
      } catch (e) {
        failed = String(e);
        throw e;
      }
    },
  };
  const review = await reviewGameLazily({
    game,
    playerIsWhite: job.white,
    analyser,
    concurrency,
    onUpdate: (review, n, total) => {
      if (failed) throw new Error(failed);
      if (
        first === undefined &&
        n > 0 &&
        review.positions.some((p) => p.isReviewedPlayer && p.mistakeRisk !== undefined)
      )
        first = performance.now() - started;
      if (n === 0 || n === 2 || n === Math.floor(total / 2))
        steps.push({ n, rows: snapshot(review) });
    },
  });
  const rows = snapshot(review, true);
  if (rows.length !== job.plies || searches.length !== job.plies + 1)
    throw new Error("Incomplete review");
  const candidates = [...game.positions.map((p) => p.fen), game.positions.at(-1)!.fenAfter].map(
    (fen) => saved.get(fen)!.map((c) => [c.uci, c.evalCp, c.mateMoves ?? null]),
  );
  const elapsed = performance.now() - started;
  return {
    id: job.id,
    engine: ENGINE_ID,
    verified,
    rows,
    steps,
    candidates,
    first,
    elapsed,
    timing: searches.map((s) => [s.width, s.ms, s.moves.length]),
  };
}
async function run() {
  const plan = (await (await fetch("/jobs")).json()) as {
    games: Job[];
    size: number;
    lanes: number;
    nnue: boolean;
    verify?: string[];
  };
  if (USE_NNUE !== plan.nnue) throw new Error("Wrong evaluator");
  await Promise.all([prepareCurve(), loadModelV4(), loadModelV6()]);
  const start = performance.now();
  const pool =
    import.meta.env.VITE_SWINDLEFISH_POLICY === "baseline"
      ? new EnginePool({ size: plan.size, threadsEach: 1 })
      : null;
  const worker = plan.verify?.length ? new EnginePool({ size: 1, threadsEach: 1 }) : undefined;
  let cursor = 0,
    count = 0;
  try {
    await Promise.all(
      Array.from({ length: plan.lanes }, async () => {
        while (cursor < plan.games.length) {
          const job = plan.games[cursor++];
          const result = await gameRun(
            pool,
            job,
            Math.max(1, Math.floor(plan.size / plan.lanes)),
            plan.verify?.includes(job.id) ? worker : undefined,
          );
          await send(result);
          status.textContent = ++count + " / " + plan.games.length;
        }
      }),
    );
    await send({
      done: true,
      elapsed: performance.now() - start,
      hits: pool?.hits,
      misses: pool?.misses,
      agent: navigator.userAgent,
    });
    status.textContent = "Complete";
  } finally {
    pool?.dispose();
    worker?.dispose();
  }
}
run().catch(async (e) => {
  status.textContent = String(e);
  await send({ error: String(e), stack: e.stack });
});
