/** Build the browser library offline and compare it with every Python prediction. */
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { gzipSync } from "node:zlib";

const root = fileURLToPath(new URL("../../", import.meta.url));
const app = join(root, "app");
const out = join(root, "data/v62/human");
const require = createRequire(join(app, "package.json"));
const { build, version } = await import(pathToFileURL(require.resolve("vite")).href);
const json = async (file) => JSON.parse(await readFile(file, "utf8"));

async function bundle(mode, source = "human") {
  const folder = join(out, mode);
  const { output } = await build({
    root: app,
    configFile: false,
    logLevel: "error",
    define: { "import.meta.env.VITE_SWINDLEFISH_EVAL": JSON.stringify(mode) },
    build: {
      target: "es2022",
      outDir: folder,
      emptyOutDir: false,
      modulePreload: false,
      reportCompressedSize: false,
      rollupOptions: {
        input: join(app, "src/model/" + source + ".ts"),
        preserveEntrySignatures: "strict",
        output: { entryFileNames: "human.mjs", chunkFileNames: "[name].mjs" },
      },
    },
  });
  const loaded = {};
  const entry = output.find((chunk) => chunk.isEntry);
  for (const chunk of output) {
    if (chunk.type !== "chunk" || (!chunk.isEntry && !entry.code.includes(chunk.fileName))) continue;
    const buf = Buffer.from(chunk.code);
    loaded[chunk.name] = { bytes: buf.length, gzip: gzipSync(buf).length };
  }
  if (source === "humanFeatures") return import(pathToFileURL(join(folder, "human.mjs")));
  const risk = mode === "nnue" ? "humanRiskNNUE" : "humanRisk";
  assert.ok(loaded.humanWeights && loaded[risk]);
  assert.ok(!loaded[mode === "nnue" ? "humanRisk" : "humanRiskNNUE"]);
  const before = performance.now();
  const { loadHumanModel, humanPrediction } = await import(pathToFileURL(join(folder, "human.mjs")));
  await loadHumanModel();
  return { loaded, loadMs: performance.now() - before, humanPrediction };
}

function query({ fen, history, moves }) {
  const { stm_rating, opp_rating, stm_clock, opp_clock } = history;
  const input = {
    fen, history, evalCp: moves[0].evalCp,
    stmRating: stm_rating, oppRating: opp_rating, stmClock: stm_clock, oppClock: opp_clock,
  };
  const candidates = moves.map((m, i) => ({
    ...m, rank: i + 1, pv: [m.uci], isMate: Math.abs(m.evalCp) === 10000,
  }));
  return { input, candidates };
}

function latency(ms) {
  ms.sort((a, b) => a - b);
  const at = (p) => ms[Math.ceil(ms.length * p) - 1];
  return { p50: at(0.50), p95: at(0.95), p99: at(0.99), max: at(1) };
}

function compare(rows, predict, mode) {
  const samples = [], cached = [];
  let moves = 0, top1 = 0, top3 = 0, covered = 0, moveLoss = 0, riskLoss = 0;
  let maxWeightError = 0, maxRiskError = 0, rankingDifferences = 0;
  for (const [i, r] of rows.entries()) {
    const { input, candidates } = query(r);
    const before = performance.now();
    const prediction = predict(input, candidates);
    const next = performance.now();
    const repeated = predict(input, candidates);
    cached.push(performance.now() - next);
    samples.push(next - before);
    assert.ok(prediction, "Rejected decision " + i);
    assert.equal(repeated, prediction);
    const ranked = r.moves.map(({ uci }, j) => ({ uci, san: r.san[j], p: r.probabilities[j] }));
    ranked.sort((a, b) => b.p - a.p);
    assert.equal(prediction.moves.length, ranked.length);
    assert.ok(Math.abs(prediction.moves.reduce((s, m) => s + m.probability, 0) - 1) < 1e-12);
    for (const [j, m] of prediction.moves.entries()) {
      moves++;
      const expected = ranked.find((c) => c.uci === m.uci);
      assert.ok(expected);
      assert.equal(m.san, expected.san);
      if (ranked[j].uci !== m.uci) rankingDifferences++;
      maxWeightError = Math.max(maxWeightError, Math.abs(expected.p - m.probability));
    }
    maxRiskError = Math.max(maxRiskError, Math.abs(prediction.risk - r.risk[mode]));
    if (r.played === undefined) continue;
    const index = prediction.moves.findIndex((m) => m.uci === r.played);
    if (index >= 0) {
      covered++;
      top1 += Number(index === 0);
      top3 += Number(index < 3);
      moveLoss -= Math.log(Math.max(1e-8, prediction.moves[index].probability));
    }
    riskLoss -= r.mistake ? Math.log(prediction.risk) : Math.log1p(-prediction.risk);
  }
  const n = rows.length;
  return {
    n, moves, maxWeightError, maxRiskError, rankingDifferences,
    ...(covered ? { covered, top1, top3, moveLoss: moveLoss / covered, riskLoss: riskLoss / n } : {}),
    latencyMs: latency(samples), cachedMs: latency(cached),
  };
}

async function checkFeatures(rows) {
  const { humanFeatures } = await bundle("features", "humanFeatures");
  const { counts } = await json(join(app, "src/model/humanWeights.json"));
  let fields = 0;
  for (const [index, r] of rows.entries()) {
    const { candidates } = query(r);
    const x = humanFeatures(r.fen, r.history, candidates, counts);
    const values = x.rows.flat();
    fields += values.length;
    const bytes = Buffer.alloc(4 * values.length);
    values.forEach((v, i) => bytes.writeFloatLE(v, 4 * i));
    assert.equal(createHash("sha256").update(bytes).digest("hex"), r.featureHash,
      "Feature mismatch at decision " + index);
  }
  return fields;
}

await mkdir(out, { recursive: true });
const rows = await json(join(out, "sample.json"));
const reference = await json(join(root, "data/v61/policy/holdout.json"));
const goldens = await json(join(app, "src/model/humanGoldens.json"));
const results = {
  node: process.version, platform: process.platform, arch: process.arch, vite: version,
  source: reference.lock,
};
for (const mode of ["classical", "nnue"]) {
  const { loaded, loadMs, humanPrediction } = await bundle(mode);
  const edges = compare(goldens, humanPrediction, mode);
  results[mode] = { loaded, loadMs, edges };
  console.log(mode, results[mode]);
  if (mode === "classical") {
    results.november = compare(rows, humanPrediction, mode);
    console.log("November", results.november);
  }
}

for (const r of [results.november, results.classical.edges, results.nnue.edges]) {
  assert.ok(r.maxWeightError < 2e-6);
  assert.ok(r.maxRiskError < 1e-11);
  assert.equal(r.rankingDifferences, 0);
}
const x = results.november;
x.matchedFeatures = await checkFeatures(rows);
assert.equal(x.matchedFeatures, x.moves * 88);
console.log("Matching float32 inputs", x.matchedFeatures);
assert.equal(x.n, reference.n);
assert.equal(x.covered, Math.round(x.n * reference.search_coverage));
assert.equal(x.top1 / x.n, reference.choices.candidate.top1);
assert.equal(x.top3 / x.n, reference.choices.candidate.top3);
assert.ok(Math.abs(x.moveLoss - reference.choices.candidate.covered_nll) < 1e-6);
assert.ok(Math.abs(x.riskLoss - reference.drop.candidate.candidate) < 1e-11);
await writeFile(join(out, "report.json"), JSON.stringify(results, null, 2) + "\n");
