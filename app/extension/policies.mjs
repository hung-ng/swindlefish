// Replay one packed variant using the same legal-move softmax as the private review worker.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { json } from "node:stream/consumers";
import { Chess } from "chess.js";
import * as ort from "../../data/v62/maia/node_modules/onnxruntime-web/dist/ort.wasm.min.mjs";
import { policy3 } from "../candidate/policy.mjs";

const variant = process.argv[2];
assert.ok(["half", "weight8", "dynamic8"].includes(variant));
ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
const inputs = await json(process.stdin);
const session = await ort.InferenceSession.create(readFileSync("../data/extension/" + variant + ".onnx"), {
  executionProviders: ["wasm"],
});
try {
  const result = [];
  for (const x of inputs) {
    const p = await policy3(ort, session, Chess, x);
    assert.deepEqual(Object.keys(p).sort(), x.moves);
    assert.ok(Math.abs(Object.values(p).reduce((sum, v) => sum + v, 0) - 1) < 1e-6);
    result.push(x.moves.map((u) => p[u]));
  }
  process.stdout.write(JSON.stringify(result));
} finally {
  await session.release();
}
