import { EnginePool } from "../src/engine/stockfish";
import { parsePgn } from "../src/lichess/pgn";
import { reviewGameLazily } from "../src/review/lazy";
import { reviewGame } from "../src/review/pipeline";
import { maiaPrediction, releaseMaia } from "../src/model/maiaClient";
import { release } from "./bridge";

function request(client, payload) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("Worker timed out")), 30000);
    client.onerror = (e) => reject(new Error(e.message));
    client.onmessage = ({ data }) => {
      clearTimeout(timer);
      if (data.error) reject(new Error(data.error));
      else resolve(data);
    };
    if (payload) client.postMessage(payload);
  });
}

async function measure(names, cases) {
  const start = performance.now();
  const clients = names.map((name) => new Worker("/maia/probe.mjs", { type: "module", name }));
  try {
    await Promise.all(clients.map((c) => request(c)));
    let bytes = 0, first;
    const times = [];
    for (const [id, { history, moves }] of cases.entries()) {
      const t = performance.now();
      const replies = await Promise.all(clients.map((c) => request(c, {
        id, history, fen: history.at(-1), rating: 1500, stm: 1500, opp: 1600,
      })));
      const end = performance.now();
      if (id === 0) first = end - start;
      else times.push(end - t);
      for (const r of replies) {
        if (!r.bytes || r.id !== id || Object.keys(r.policy).length !== moves.length ||
            !moves.every((u) => r.policy[u] >= 0) ||
            Math.abs(Object.values(r.policy).reduce((a, b) => a + b, 0) - 1) > 1e-6)
          throw new Error("Invalid worker result " + JSON.stringify([names, id, r.bytes]));
      }
      bytes = Math.max(bytes, replies.reduce((sum, r) => sum + r.bytes, 0));
    }
    times.sort((a, b) => a - b);
    const pct = (p) => times[Math.ceil(p * times.length) - 1];
    return { workers: names.join("+"), first, bytes, warm: times.length, p50: pct(.5), p95: pct(.95) };
  } finally {
    for (const c of clients) c.terminate();
  }
}

async function review() {
  const game = parsePgn(`[White "White"]
[Black "Black"]
[WhiteElo "1560"]
[BlackElo "1780"]
[TimeControl "60+0"]
[Result "1-0"]

1. e4 { [%clk 0:01:00] } e5 { [%clk 0:01:00] }
2. Nf3 { [%clk 0:00:55] } Nc6 { [%clk 0:00:48] }
3. Bc4 { [%clk 0:00:07] } Bc5 { [%clk 0:00:02] }
4. O-O { [%clk 0:00:05] } Nf6 { [%clk 0:00:01] } 1-0`);
  const pool = new EnginePool({ size: 1, threadsEach: 1 });
  const seen = new Map();
  try {
    const streamed = await reviewGameLazily({
      game, playerIsWhite: false, from: 4, concurrency: 2, onUpdate() {},
      analyser: { async analyse(fen, width) {
        const lines = await pool.analyse(fen, width);
        seen.set(fen, lines);
        return lines;
      } },
    });
    const batch = await reviewGame(game, false, { async analyse(fen) { return seen.get(fen); } });
    if (seen.size !== 9 || streamed.positions.length !== 8 ||
        JSON.stringify(batch.positions) !== JSON.stringify(streamed.positions))
      throw new Error("Sequential and out-of-order reviews disagree");
    let warnings = 0;
    for (const row of batch.positions.filter((p) => p.isReviewedPlayer)) {
      const trial = maiaPrediction(row.input, seen.get(row.input.fen));
      if (!trial || !(row.mistakeRisk >= 0 && row.mistakeRisk <= 1) ||
          row.mistakeRisk === trial.risk || !row.likelyMoves?.length ||
          Math.abs(row.likelyMoves.reduce((sum, m) => sum + m.probability, 0) - 1) > 1e-6)
        throw new Error("Candidate fallback or invalid warning");
      warnings++;
    }
    if (warnings !== 4) throw new Error("Missing predictions");
    return { plies: batch.positions.length, searches: seen.size, warnings };
  } finally {
    pool.dispose();
    releaseMaia();
    release();
  }
}

const output = document.querySelector("pre");
const result = { browser: navigator.userAgent, isolated: crossOriginIsolated, timings: [] };
try {
  const cases = await (await fetch("/cases.json")).json();
  if (cases.length !== 101) throw new Error("Missing benchmark cases");
  const arms = [["maia"], ["maia3"], ["maia", "maia3"]];
  for (let i = 0; i < 3; ++i) {
    for (const names of arms) {
      result.timings.push(await measure(names, cases));
      output.textContent = JSON.stringify(result);
    }
    arms.push(arms.shift());
  }
  result.review = await review();
} catch (error) {
  result.error = String(error);
}
output.textContent = JSON.stringify(result);
