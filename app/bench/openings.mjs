/** Run the live v6.1 score on opening prefixes. No player identities or results enter here. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { createInterface } from "node:readline";
import { DEFAULT_POSITION } from "chess.js";
import { build } from "vite";
import { average, limit, smooth, isotonic } from "./openingClock.mjs";

const root = resolve("../data/openings");
const outDir = resolve(root, "modules");
if (process.argv.includes("--build")) {
  await build({
    configFile: false,
    logLevel: "error",
    publicDir: false,
    define: {
      "import.meta.env.VITE_SWINDLEFISH_CURVE": JSON.stringify("v6.1"),
      "import.meta.env.VITE_SWINDLEFISH_CLOCK": JSON.stringify("last3"),
      "import.meta.env.VITE_SWINDLEFISH_EVAL": JSON.stringify("classical"),
    },
    build: {
      outDir,
      target: "es2022",
      modulePreload: false,
      rollupOptions: {
        input: {
          pipeline: "src/review/pipeline.ts",
          history: "src/model/featuresV4.ts",
          pgn: "src/lichess/pgn.ts",
          forecast: "src/model/forecastV5.ts",
          curve: "src/model/curve.ts",
          scores: "src/model/winprob.ts",
          input: "src/review/modelInput.ts",
        },
        preserveEntrySignatures: "strict",
        output: { entryFileNames: "[name].mjs", chunkFileNames: "[name]-[hash].mjs" },
      },
    },
  });
  process.exit(0);
}
const load = (name) => import(resolve(outDir, name + ".mjs"));
const { parsePgn } = await load("pgn");
const { assembleReview } = await load("pipeline");
const { forecastOutcome, geometry, startingScore } = await load("forecast");
const { toModelInput } = await load("input");
const { historyFeatures } = await load("history");
assert.equal((await load("curve")).ACTIVE_CURVE, "v6.1");
await (await load("scores")).prepareCurve();
const book = process.argv.includes("--exits") ? "exits.json" : "book.json";
const { lines, scores } = JSON.parse(readFileSync(resolve(root, book)));
const test = process.argv.includes("--test");
const trajectory = process.argv.includes("--trajectory");
const weights = process.argv.includes("--confirm")
  ? JSON.parse(readFileSync(resolve(root, "fit.json"))).clock
  : null;

function fullReview(game, clocks) {
  const { wr, br, base, inc, white, moves, searches } = game;
  const text = moves.map((san, i) => {
    const prefix = i % 2 === 0 ? 1 + i / 2 + ". " : "";
    const s = clocks[i];
    const clk =
      "0:" + String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
    return prefix + san + " { [%clk " + clk + "] }";
  });
  // Use a neutral placeholder result. Only board positions and clocks are inputs.
  const parsed = parsePgn(`[Site "https://lichess.org/analysis"]
[White "White"]
[Black "Black"]
[WhiteElo "${wr}"]
[BlackElo "${br}"]
[TimeControl "${base}+${inc}"]
[Result "1/2-1/2"]

${text.join(" ")} 1/2-1/2`);
  const candidates = searches.map((rows) =>
    rows.map(([uci, evalCp, d], i) => ({
      uci,
      evalCp,
      isMate: d !== null,
      mateMoves: d ?? undefined,
      rank: i + 1,
      pv: [uci],
    })),
  );
  return assembleReview(parsed, white, candidates);
}

function prefix(line, wr, br, base, inc, white, clocks) {
  const moves = line.split(" ");
  const fens = [DEFAULT_POSITION];
  const positions = [];
  for (let i = 0; i < clocks.length; i++) {
    const next = lines[moves.slice(0, i + 1).join(" ")];
    if (!next) break;
    if (i >= 2 && (clocks[i] < 0 || clocks[i] > clocks[i - 2] + inc)) break;
    positions.push({
      stmIsWhite: i % 2 === 0,
      fen: fens[i],
      fenAfter: next.fen,
      whiteClock: i > 0 ? positions[i - 1].whiteClockAfter : base,
      blackClock: i > 0 ? positions[i - 1].blackClockAfter : base,
      whiteClockAfter: i % 2 === 0 ? clocks[i] : clocks[i - 1],
      blackClockAfter: i % 2 === 1 ? clocks[i] : (clocks[i - 1] ?? base),
    });
    fens.push(next.fen);
  }
  const searches = fens.map((fen, i) => scores[fen][Number((i % 2 === 0) === white)]);
  return {
    wr,
    br,
    base,
    inc,
    white,
    moves: moves.slice(0, positions.length),
    positions,
    searches,
    whiteRating: wr,
    blackRating: br,
    baseSeconds: base,
    increment: inc,
    evalAt: (i) => searches[i][0][1],
  };
}

function evaluate(game, n) {
  const { positions, base, inc, searches } = game;
  const history = historyFeatures(game, n);
  const fen = positions[n - 1].fenAfter;
  Object.assign(history, geometry(fen));
  const input = toModelInput({
    evalCp: game.evalAt(n),
    stmRating: history.stm_rating,
    oppRating: history.opp_rating,
    stmClock: history.stm_clock,
    oppClock: history.opp_clock,
    initialClock: base,
    fen,
    side: n % 2 === 0 ? "w" : "b",
    timeControl: base + "+" + inc,
    increment: inc,
  });
  input.history = history;
  input.site = "lichess";
  if (input.isMate) input.mateMoves = searches[n][0][2];
  return 1 - forecastOutcome(input, true, "v6.1").score;
}

function replay([line, wr, br, base, inc, white, sweep, ...clocks], check) {
  const game = prefix(line, wr, br, base, inc, white, clocks);
  const size = game.positions.length;
  if (size < (trajectory ? 1 : 2)) return [];
  const observed = check ? fullReview(game, clocks) : null;
  const output = [];
  if (trajectory) {
    const start = startingScore(wr, br, base, inc, "v6.1");
    if (check) assert.equal(start, observed[0].beforeForecast.score);
    // Store Black's pregame expectation to preserve the alternating perspective.
    output.push([1 - start, 1 - start, 1 - start, null, null]);
  }
  for (let n = trajectory ? 1 : 2; n <= size; n++) {
    const value = evaluate(game, n);
    if (check) assert.equal(value, 1 - observed[n - 1].afterForecast.score);
    const edge = n <= 2 || n === 7;
    const before = edge ? 0 : clocks[n - 3] + inc;
    const spent = before - clocks[n - 1];
    const record = [value, value, value, null, null];
    if (weights) record.push(value);
    if (test && !edge && before > limit + 1) {
      const memo = new Map([[spent, value]]);
      const pos = game.positions[n - 1];
      const field = pos.stmIsWhite ? "whiteClockAfter" : "blackClockAfter";
      function read(t) {
        if (!memo.has(t)) {
          pos[field] = before - t;
          memo.set(t, evaluate(game, n));
          pos[field] = clocks[n - 1];
        }
        return memo.get(t);
      }
      record[1] = average(read, spent);
      record[2] = smooth(read, spent);
      const fitted = weights && (sweep || spent < limit) ? isotonic(read, weights[n]) : null;
      if (fitted && spent < limit) record[5] = fitted[spent];
      if (sweep) {
        record[3] = Array.from({ length: limit + 2 }, (_, t) => [
          read(t),
          average(read, t),
          smooth(read, t),
          ...(fitted ? [fitted[t] ?? read(t)] : []),
        ]);
      }
      if (check) {
        // End the test game at this move to avoid altering a later clock.
        const variant = {
          ...game,
          moves: game.moves.slice(0, n),
          searches: game.searches.slice(0, n + 1),
        };
        const original = observed[n - 1];
        for (const t of [0, limit]) {
          const changed = clocks.slice(0, n);
          changed[n - 1] = before - t;
          const turn = fullReview(variant, changed)[n - 1];
          assert.equal(read(t), 1 - turn.afterForecast.score);
          assert.equal(turn.graded.cost, original.graded.cost);
          assert.equal(turn.classification.label, original.classification.label);
        }
        record[4] = original.graded.cost;
      }
    }
    output.push(record);
  }
  return output;
}

if (process.argv.includes("--example")) {
  const examples = [
    [180, 180],
    [178, 177],
  ].map(([w, b]) => {
    const args = ["e4 e5 Nf3", 1812, 1789, 180, 0, true];
    const clocks = [w, b, w - 8];
    const [, turn] = replay([...args, true, ...clocks], true);
    const fast = [w, b, w - 2];
    const slowTurn = fullReview(prefix(...args, clocks), clocks)[2];
    const fastTurn = fullReview(prefix(...args, fast), fast)[2];
    assert.equal(fastTurn.classification.label, slowTurn.classification.label);
    assert.equal(fastTurn.graded.cost, slowTurn.graded.cost);
    assert.equal(1 - fastTurn.afterForecast.score, turn[3][2][0]);
    return { start: [w, b], label: slowTurn.classification.label, cost: turn[4], curve: turn[3] };
  });
  console.log(JSON.stringify(examples));
} else {
  for await (const batch of createInterface({ input: process.stdin })) {
    const cases = JSON.parse(batch);
    console.log(JSON.stringify(cases.map((x, i) => replay(x, i % 401 === 0))));
  }
}
