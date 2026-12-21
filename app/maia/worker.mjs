import * as ort from "./ort.wasm.min.mjs";
import { Chess } from "./chess.js";
import { maiaPolicy, nearestBand } from "./maia_v62.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
ort.env.wasm.wasmPaths = new URL("./", self.location.href).href;
let session;
let band;
let queue = Promise.resolve();

async function infer({ id, fen, rating }) {
  const target = nearestBand(rating);
  if (!session || target !== band) {
    await session?.release();
    session = undefined;
    session = await ort.InferenceSession.create(
      new URL("maia-" + target + ".onnx", self.location.href).href,
      { executionProviders: ["wasm"] },
    );
    band = target;
  }
  const policy = await maiaPolicy(ort, session, new Chess(fen));
  self.postMessage({ id, policy });
}

self.onmessage = ({ data }) => {
  queue = queue
    .then(() => infer(data))
    .catch((error) => {
      self.postMessage({ id: data.id, error: String(error) });
    });
};
