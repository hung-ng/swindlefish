const state = document.querySelector("output");
const detail = document.querySelector("pre");
const report = { ua: navigator.userAgent, isolated: crossOriginIsolated, runs: [] };

function next(worker, message) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Worker timed out")), 30000);
    worker.onerror = (e) => { clearTimeout(timer); reject(new Error(e.message)); };
    worker.onmessage = ({ data }) => {
      clearTimeout(timer);
      if (data.error) reject(new Error(data.error));
      else resolve(data);
    };
    if (message) worker.postMessage(message);
  });
}

async function measure(variant, positions) {
  const started = performance.now();
  const workers = [new Worker("/maia/probe.mjs", { type: "module", name: "maia" })];
  try {
    if (variant !== "maia") workers.push(new Worker("/" + variant + "/probe.mjs",
      { type: "module", name: "maia3" }));
    await Promise.all(workers.map((worker) => next(worker)));
    let cold, bytes = 0;
    const warm = [], picks = [];
    for (const [id, { history, moves }] of positions.entries()) {
      const t = performance.now();
      const replies = await Promise.all(workers.map((worker) => next(worker, {
        id, history, fen: history.at(-1), rating: 1500, stm: 1500, opp: 1600,
      })));
      const end = performance.now();
      if (id) warm.push(end - t);
      else cold = end - started;
      for (const { id: got, policy } of replies) {
        if (got !== id || Object.keys(policy).length !== moves.length ||
            !moves.every((u) => policy[u] >= 0) ||
            Math.abs(Object.values(policy).reduce((a, b) => a + b, 0) - 1) > 1e-6)
          throw new Error("Illegal or unnormalized reply");
      }
      const p = replies.at(-1).policy;
      picks.push(moves.reduce((a, b) => p[a] >= p[b] ? a : b));
      bytes = Math.max(bytes, replies.reduce((sum, data) => sum + data.bytes, 0));
    }
    warm.sort((a, b) => a - b);
    if (warm.length !== 50 || !bytes) throw new Error("Incomplete timing or memory measurements");
    return { variant, cold, bytes, p50: (warm[24] + warm[25]) / 2, p95: warm[47], picks };
  } finally {
    for (const w of workers) w.terminate();
  }
}

try {
  const cases = await (await fetch("/cases")).json();
  const order = ["maia", "original", "half", "weight8", "dynamic8"];
  for (let run = 0; run < 3; ++run) {
    for (const variant of order) {
      state.textContent = "Run " + (run + 1) + " of 3 · " + variant;
      const result = await measure(variant, cases);
      report.runs.push(result);
      detail.textContent += variant + "   " + result.p50.toFixed(1) + " ms   " +
        (result.bytes / 1048576).toFixed(1) + " MiB\n";
      await new Promise((resolve) => setTimeout(resolve, 150));
    }
    order.push(...order.splice(0, 2));
  }
} catch (error) {
  report.error = state.textContent + " · " + String(error);
}
const saved = await fetch("/" + document.querySelector("script").dataset.key,
  { method: "POST", body: JSON.stringify(report) });
state.textContent = report.error ?? (saved.ok ? "Complete · 15 runs" : "Could not save measurements");
