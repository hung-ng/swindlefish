// Run the actual trial and candidate modules. Only the worker transport changes in Node.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { json } from "node:stream/consumers";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { Chess } from "chess.js";
import { build } from "vite";
import * as ort from "../../data/v62/maia/node_modules/onnxruntime-web/dist/ort.wasm.min.mjs";
import { maiaPolicy, nearestBand } from "../../research/scripts/maia_v62.mjs";
import { integration, trialEnv } from "./build.mjs";
import { policy3 } from "./policy.mjs";

trialEnv();
const outDir = resolve("../data/candidate/modules");
await build({
  configFile: false, mode: "trial", publicDir: false, logLevel: "error",
  plugins: [integration()],
  build: {
    target: "es2022", outDir, emptyOutDir: true, modulePreload: false,
    rollupOptions: {
      input: {
        lazy: "src/review/lazy.ts", trial: "src/model/movePrediction.ts",
        maia: "src/model/maiaClient.ts", forecast: "src/model/forecastV5.ts",
        bridge: "candidate/bridge.ts", fit: "candidate/calibration.ts",
      },
      preserveEntrySignatures: "strict",
      output: { entryFileNames: "[name].mjs", chunkFileNames: "[name]-[hash].mjs" },
    },
  },
});
const load = (name) => import(pathToFileURL(resolve(outDir, name + ".mjs")).href);
const trial = await load("trial");
const bridge = await load("bridge");
const { releaseMaia } = await load("maia");
const { forecastOutcome, loadModelV61 } = await load("forecast");
const { slopes, warning } = await load("fit");
await Promise.all([loadModelV61(), trial.prepareMovePrediction()]);

const { clocks, turns, special } = await json(process.stdin);
const scores = clocks.map(({ fen, eval_scalar: evalCp, is_mate, ...fields }) => {
  const history = Object.fromEntries(Object.entries(fields).map(([k, v]) => [k, v ?? NaN]));
  const input = {
    fen, evalCp, isMate: !!is_mate, mateMoves: history.mate_moves,
    site: "lichess", side: fen.split(" ")[1], history,
  };
  const live = forecastOutcome(input, true, "v6.1");
  return [forecastOutcome(input, false, "v6.1").score, live.score, live.outcome.flag];
});

globalThis.document = { baseURI: pathToFileURL(outDir).href };
let current;
class ReplayWorker {
  constructor(url) {
    this.modern = url.pathname.endsWith("/worker3.mjs");
  }
  postMessage({ id, ...request }) {
    const { x, old, modern } = current;
    assert.deepEqual(request, this.modern ? x : { fen: x.history.at(-1), rating: x.stm });
    this.onmessage({ data: { id, policy: this.modern ? modern : old } });
  }
  terminate() {}
}

ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
const session = (path) => ort.InferenceSession.create(readFileSync(path), { executionProviders: ["wasm"] });
const net = await session("../data/candidate/maia3.onnx");
const predictions = new Array(turns.length);
// Emscripten sets global.Worker during the first session initialization.
globalThis.Worker = ReplayWorker;
const checks = [];
try {
  for (const x of special) checks.push(await policy3(ort, net, Chess, x));
  for (const band of new Set(turns.map(({ x }) => nearestBand(x.stm)))) {
    const original = await session("../data/v62/maia/maia-" + band + ".onnx");
    try {
      for (const [i, { x, sf }] of turns.entries()) {
        if (nearestBand(x.stm) !== band) continue;
        const { history, stm, opp, moves } = x;
        const fen = history.at(-1);
        const old = await maiaPolicy(ort, original, new Chess(fen));
        const modern = await policy3(ort, net, Chess, x);
        assert.deepEqual(Object.keys(old).sort(), moves);
        assert.deepEqual(Object.keys(modern).sort(), moves);
        current = { x: { history, stm, opp }, old, modern };
        await Promise.all([trial.prefetchMovePolicy(fen, stm), bridge.prefetch(current.x)]);
        const input = { fen, site: "lichess", history: {
          stm_rating: stm, opp_rating: opp, base_seconds: x.base, increment: x.inc,
          stm_clock: x.clock, opp_clock: x.other, ply: x.ply,
        } };
        const lines = sf.map(([uci, evalCp, mateMoves], n) => ({
          uci, evalCp, rank: n + 1, isMate: mateMoves != null, mateMoves, pv: [uci],
        }));
        const base = trial.movePrediction(input, lines);
        const candidate = bridge.prediction(input, lines, current.x);
        assert.ok(base?.moves && candidate?.moves && base.risk !== candidate.risk);
        predictions[i] = [base, candidate].map(({ risk, moves: listed }, j) => ({
          risk, first: listed[0].uci, p: moves.map((u) => (j ? modern : old)[u]),
        }));
      }
    } finally {
      await original.release();
    }
  }
} finally {
  releaseMaia();
  bridge.release();
  await net.release();
}
process.stdout.write(JSON.stringify({ slopes, warning, scores, predictions, checks }));
