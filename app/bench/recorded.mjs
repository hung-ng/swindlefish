import { readFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { build } from "vite";

const root = resolve("../data/depth11");
const out = join(root, "threshold");
const read = async (file) => JSON.parse(await readFile(join(root, file), "utf8"));
await build({
  configFile: false,
  logLevel: "error",
  define: {
    "import.meta.env.VITE_SWINDLEFISH_CURVE": JSON.stringify("v6.1"),
    "import.meta.env.VITE_SWINDLEFISH_EVAL": JSON.stringify("nnue"),
    "import.meta.env.VITE_SWINDLEFISH_CLOCK": JSON.stringify("last3"),
    "import.meta.env.VITE_SWINDLEFISH_POLICY": JSON.stringify("baseline"),
  },
  build: {
    target: "es2022",
    outDir: out,
    modulePreload: false,
    rollupOptions: {
      input: {
        pipeline: "src/review/pipeline.ts",
        pgn: "src/lichess/pgn.ts",
        forecast: "src/model/forecastV5.ts",
      },
      preserveEntrySignatures: "strict",
      output: { entryFileNames: "[name].mjs", chunkFileNames: "[name]-[hash].mjs" },
    },
  },
});
const load = (name) => import(pathToFileURL(join(out, name + ".mjs")).href);
const { assembleReview } = await load("pipeline");
const { parsePgn } = await load("pgn");
const { loadModelV61 } = await load("forecast");
await loadModelV61();

const candidates = (moves) =>
  moves.map(([uci, evalCp, d], i) => ({
    uci,
    evalCp,
    rank: i + 1,
    pv: [uci],
    isMate: d !== null,
    mateMoves: d ?? undefined,
  }));

export { assembleReview, parsePgn, read, candidates };
