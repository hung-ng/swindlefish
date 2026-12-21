// Stockfish 16 uses a classic worker. Its URL fragment names the WASM file.
const asset = (name) => new URL(name, location.href).href;
const engine = "stockfish-nnue-16-single";
const network = "nn-5af11540bbfe.nnue";

function exchange(worker, commands, finished) {
  return new Promise((resolve, reject) => {
    const lines = [];
    const stop = () => {
      clearTimeout(timer);
      worker.onerror = worker.onmessage = null;
    };
    const fail = (message) => {
      stop();
      reject(new Error(message + " " + lines.slice(-3).join(" ")));
    };
    const timer = setTimeout(() => fail("Stockfish timed out"), 120000);
    worker.onerror = (event) => fail(event.message);
    worker.onmessage = ({ data }) => {
      lines.push(String(data));
      if (String(data).startsWith(finished)) {
        stop();
        resolve(lines);
      }
    };
    for (const cmd of commands) worker.postMessage(cmd);
  });
}

async function initialize(nnue) {
  const start = performance.now();
  const worker = new Worker(asset(engine + ".js") + "#" + encodeURIComponent(asset(engine + ".wasm")));
  try {
    const options = await exchange(worker, ["uci"], "uciok");
    if (!options.some((line) => line.startsWith("id name Stockfish 16 "))) {
      throw new Error("Expected Stockfish 16");
    }
    const settings = ["setoption name Hash value 16"];
    if (nnue) settings.push("setoption name EvalFile value " + asset(network));
    settings.push("setoption name Use NNUE value " + nnue, "isready");
    const ready = await exchange(worker, settings, "readyok");
    if (nnue && !ready.includes("Load eval file success: 1")) throw new Error("NNUE network unavailable");
    return { worker, initMs: performance.now() - start };
  } catch (error) {
    worker.terminate();
    throw error;
  }
}

async function search(worker, nnue, fen, depth, lines) {
  const start = performance.now();
  const output = await exchange(worker, [
    "setoption name MultiPV value " + lines,
    "ucinewgame",
    "position fen " + fen,
    "go depth " + depth,
  ], "bestmove");
  const ms = performance.now() - start;
  const mode = nnue ? "NNUE" : "classical";
  if (!output.includes("info string " + mode + " evaluation enabled.")) {
    throw new Error("Wrong evaluator for " + mode + ": " + output.slice(0, 2));
  }
  const moves = [];
  for (const line of output) {
    const m = line.match(/^info depth (\d+) .*?multipv (\d+) score (cp|mate) (-?\d+).*? pv (\S+)/);
    if (m && Number(m[1]) === depth) moves[Number(m[2]) - 1] = [m[5], m[3], Number(m[4])];
  }
  if (!moves[0] || moves[0][0] !== output.at(-1).split(" ")[1]) throw new Error("Missing principal variation");
  return { ms, moves };
}

async function save(data) {
  const response = await fetch("record", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
  if (!response.ok) throw new Error("Recording failed");
}

async function run() {
  const jobs = await (await fetch("jobs")).json();
  const engines = [];
  try {
    for (const enabled of [false, true]) engines.push(await initialize(enabled));
    for (const {worker} of engines) worker.postMessage("setoption name MultiPV value 1");
    const warm = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
    for (const [index, { worker }] of engines.entries()) await search(worker, Boolean(index), warm, 12, 1);
    await save({browser: navigator.userAgent, initMs: engines.map((e) => e.initMs)});
    for (const [index, { fen, lines }] of jobs.entries()) {
      const row = { index };
      // Rotate search order to distribute transient CPU load across settings.
      const modes = [[0, 12, "classical"], [1, 12, "nnue"], [1, 11, "fast"]];
      for (let i = 0; i < modes.length; ++i) {
        const [id, depth, key] = modes[(index + i) % modes.length];
        row[key] = await search(engines[id].worker, Boolean(id), fen, depth, lines);
      }
      await save(row);
    }
    await save({ done: true });
  } finally {
    for (const engine of engines) engine.worker.terminate();
  }
}

run().catch((error) => save({error: String(error)}));
