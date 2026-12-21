/** Run the private trial on recorded classical searches, one JSON game per line. */
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";
import { Chess } from "chess.js";
import { build } from "vite";
import { maiaBatch, nearestBand } from "../../research/scripts/maia_v62.mjs";
import * as ort from "../../data/v62/maia/node_modules/onnxruntime-web/dist/ort.node.min.mjs";

const outDir = resolve("../data/grading/modules");
await build({
  configFile: false,
  logLevel: "error",
  publicDir: false,
  define: {
    "import.meta.env.VITE_SWINDLEFISH_CURVE": JSON.stringify("v6.1"),
    "import.meta.env.VITE_SWINDLEFISH_EVAL": JSON.stringify("classical"),
    "import.meta.env.VITE_SWINDLEFISH_CLOCK": JSON.stringify("last3"),
    "import.meta.env.VITE_SWINDLEFISH_POLICY": JSON.stringify("maia"),
  },
  build: {
    target: "es2022",
    outDir,
    modulePreload: false,
    rollupOptions: {
      input: {
        pipeline: "src/review/pipeline.ts",
        pgn: "src/lichess/pgn.ts",
        forecast: "src/model/forecastV5.ts",
        scores: "src/model/winprob.ts",
        material: "src/model/matingMaterial.ts",
        policy: "src/model/movePrediction.ts",
        maia: "src/model/maiaClient.ts",
      },
      preserveEntrySignatures: "strict",
      output: { entryFileNames: "[name].mjs", chunkFileNames: "[name]-[hash].mjs" },
    },
  },
});
const load = (name) => import(pathToFileURL(resolve(outDir, name + ".mjs")).href);
const { parsePgn } = await load("pgn");
const { assembleReview } = await load("pipeline");
const { scoreBounds } = await load("material");
const { prefetchMovePolicy } = await load("policy");
const { releaseMaia } = await load("maia");
const { forecastOutcome, loadModelV6 } = await load("forecast");
const { practicalScore, prepareCurve, loadModelV4 } = await load("scores");
await Promise.all([prepareCurve(), loadModelV4(), loadModelV6()]);

// Reuse the app's worker protocol. Only transport and batching differ in Node.
const sessions = new Map();
ort.env.wasm.numThreads = 1;
let policies;
globalThis.document = { baseURI: pathToFileURL(outDir).href };
class ReplayWorker {
  postMessage({ id, fen, rating }) {
    this.onmessage({ data: { id, policy: policies.get(JSON.stringify([fen, rating])) } });
  }
  terminate() {}
};

async function prefetch(game, white, lines) {
  const rating = white ? game.whiteRating : game.blackRating;
  const band = nearestBand(rating);
  if (!sessions.has(band)) {
    const bytes = await readFile("../data/v62/maia/maia-" + band + ".onnx");
    sessions.set(band, await ort.InferenceSession.create(bytes, { executionProviders: ["wasm"] }));
  }
  globalThis.Worker = ReplayWorker;
  policies = new Map();
  const positions = game.positions.filter((p, i) => i && p.stmIsWhite === white && lines[i].length > 1);
  for (let start = 0; start < positions.length; start += 16) {
    const batch = positions.slice(start, start + 16);
    const boards = batch.map((p) => new Chess(p.fen));
    const reply = await maiaBatch(ort, sessions.get(band), boards);
    for (const [i, { fen }] of batch.entries()) {
      policies.set(JSON.stringify([fen, rating]), reply[i]);
      await prefetchMovePolicy(fen, rating);
    }
  }
}

async function review({ job, lines }) {
  const game = parsePgn(job.pgn);
  assert(game.clockTagged && game.positions.length === job.plies);
  assert.equal(lines.length, job.plies + 1);
  await prefetch(game, job.white, lines);
  const candidates = lines.map((list) => list.map(([uci, evalCp, d], i) => ({
    uci, evalCp, isMate: d !== null, mateMoves: d ?? undefined, rank: i + 1, pv: [uci],
  })));
  const positions = assembleReview(game, job.white, candidates);
  assert.equal(positions.length, job.plies);
  if (game.ending === "checkmate") assert.equal(positions.at(-1).graded.cost, 0);
  const rows = positions.map((p, i) => {
    const x = p.input;
    const h = x.history;
    const { lo, hi } = scoreBounds(x.fen, x.side);
    if (i) {
      assert.equal(h.ply, i);
      assert.equal(h.stm_clock, x.stmClock);
      assert.equal(h.opp_clock, x.oppClock);
      assert.equal(forecastOutcome(x, false, "v6.1").score, p.graded.scoreBefore);
      if (p.isReviewedPlayer && lines[i].length > 1) {
        assert.equal(p.likelyMoves?.length, lines[i].length, "Missing policy " + job.id + "/" + i);
      }
    }
    return {
      ply: p.ply, white: p.moverIsWhite, own: p.isReviewedPlayer,
      cp: x.evalCp, stm: x.stmClock, opp: x.oppClock,
      stm_rating: x.stmRating, opp_rating: x.oppRating,
      stm_legal_moves: h?.stm_legal_moves, in_check: h?.in_check,
      can_win: hi === 1, can_lose: lo === 0,
      v2: practicalScore(x, "v2"), v4: practicalScore(x, "v4"),
      v6: practicalScore(x, "v6"), played: p.graded.scoreBefore,
      cost: p.graded.cost, label: p.classification?.label,
      risk: p.mistakeRisk, top: p.likelyMoves?.slice(0, 3).map((m) => m.uci),
    };
  });
  return { id: job.id, ending: game.ending, rows };
}

try {
  for await (const line of createInterface({ input: process.stdin })) {
    process.stdout.write(JSON.stringify(await review(JSON.parse(line))) + "\n");
  }
} finally {
  releaseMaia();
  for (const session of sessions.values()) await session.release();
}
