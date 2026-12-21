import * as ort from "./ort.wasm.min.mjs";
import { Chess } from "./chess.js";
import { policy3 } from "./policy.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
ort.env.wasm.wasmPaths = new URL("./", self.location.href).href;
let session;
let queue = Promise.resolve();

async function infer(data) {
  session ??= await ort.InferenceSession.create(new URL("maia3.onnx", self.location.href).href, {
    executionProviders: ["wasm"],
  });
  const policy = await policy3(ort, session, Chess, data);
  self.postMessage({ id: data.id, policy });
}

self.onmessage = ({ data }) => {
  queue = queue.then(() => infer(data)).catch((error) => {
    self.postMessage({ id: data.id, error: String(error) });
  });
};
