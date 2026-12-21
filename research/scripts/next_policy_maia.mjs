// Run the existing review policy on pre-move FENs with one WASM thread.
import { readFileSync } from "node:fs";
import { Chess } from "../../app/node_modules/chess.js/dist/cjs/chess.js";
import * as ort from "../../data/v62/maia/node_modules/onnxruntime-web/dist/ort.wasm.min.mjs";
import { maiaBatch, nearestBand } from "./maia_v62.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
const cases = JSON.parse(readFileSync(0, "utf8"));
const output = new Array(cases.length);
for (const band of new Set(cases.map(({ elo }) => nearestBand(elo)))) {
  const weights = readFileSync(`data/v62/maia/maia-${band}.onnx`);
  const session = await ort.InferenceSession.create(weights, { executionProviders: ["wasm"] });
  try {
    const indices = cases.flatMap(({ elo }, i) => nearestBand(elo) === band ? [i] : []);
    for (let i = 0; i < indices.length; i += 16) {
      const batch = indices.slice(i, i + 16);
      const boards = batch.map((j) => new Chess(cases[j].fen));
      const policies = await maiaBatch(ort, session, boards);
      batch.forEach((j, k) => { output[j] = policies[k]; });
    }
  } finally {
    await session.release();
  }
}
process.stdout.write(JSON.stringify(output));
