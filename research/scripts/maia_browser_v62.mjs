import * as ort from "./ort.wasm.min.mjs";
import { Chess } from "./chess.js";
import { maiaBatch, maiaPolicy, nearestBand } from "./maia_v62.mjs";

ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
ort.env.wasm.wasmPaths = new URL("./", self.location.href).href;

// Compare evaluating replies to twenty alternatives on the same board.
async function replies(session, cases) {
  const timings = [];
  const stride = Math.max(1, Math.floor(cases.length / 32));
  for (let id = 0; id < Math.min(32 * stride, cases.length); id += stride) {
    const board = new Chess(cases[id].fen);
    const moves = board.moves({ verbose: true });
    if (moves.length < 20) continue;
    const positions = moves.slice(0, 20).map((move) => {
      board.move(move);
      const fen = board.fen();
      board.undo();
      return fen;
    });
    const sample = { id, maxTV: 0 };
    const results = [];
    // Alternate the order to spread any warm-up cost.
    for (const width of timings.length % 2 ? [20, 1] : [1, 20]) {
      const start = performance.now();
      const policies = [];
      for (let i = 0; i < positions.length; i += width) {
        const boards = positions.slice(i, i + width).map((fen) => new Chess(fen));
        policies.push(...await maiaBatch(ort, session, boards));
      }
      sample[width] = performance.now() - start;
      results.push(policies);
    }
    results[0].forEach((p, i) => {
      const q = results[1][i];
      const tv = Object.keys(p).reduce((sum, m) => sum + Math.abs(p[m] - q[m]) / 2, 0);
      if (!Number.isFinite(tv) || Object.keys(q).length !== Object.keys(p).length) {
        throw new Error("Different legal moves in batch");
      }
      sample.maxTV = Math.max(sample.maxTV, tv);
    });
    timings.push(sample);
  }
  return timings;
}

async function benchmark() {
  const cases = await (await fetch("/cases")).json();
  const bands = new Set([1500, ...cases.map(({ elo }) => nearestBand(elo))]);
  const results = [];
  const loads = [];
  let groups;
  for (const band of bands) {
    const start = performance.now();
    self.postMessage("Loading Maia " + band);
    const session = await ort.InferenceSession.create("/maia-" + band + ".onnx", {
      executionProviders: ["wasm"],
    });
    const load = { band, ms: performance.now() - start };
    loads.push(load);
    try {
      for (const [id, { fen, elo }] of cases.entries()) {
        if (band !== 1500 && band !== nearestBand(elo)) continue;
        const t = performance.now();
        const policy = await maiaPolicy(ort, session, new Chess(fen));
        const ms = performance.now() - t;
        if (!load.first) load.first = performance.now() - start;
        results.push({ id, band, ms, policy });
        if (results.length % 100 === 0) self.postMessage("Completed " + results.length);
      }
      if (band === 1500) groups = await replies(session, cases);
    } finally {
      await session.release();
    }
  }
  return { userAgent: navigator.userAgent, ort: ort.env.versions.web, loads, results, groups };
}

async function record(data) {
  const response = await fetch("/record", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error("Cannot save benchmark " + response.status);
  self.postMessage(data.error ?? "Saved " + data.results.length + " predictions");
  self.close();
}

benchmark().then(record, (error) => record({ error: String(error) + "\n" + error.stack }));
