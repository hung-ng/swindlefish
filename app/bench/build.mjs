import { build } from "vite";
import { maiaAssets } from "../maia/assets.mjs";
import { resolve } from "node:path";

const mode = process.argv[2] ?? "classical";
const study = process.argv[4] ?? "v62";
if (!["v62", "depth11"].includes(study)) throw new Error("Unknown study");
if (!["classical", "nnue", "nnue11"].includes(mode)) throw new Error("Unknown evaluator");
process.env.VITE_SWINDLEFISH_CURVE = "v6.1";
process.env.VITE_SWINDLEFISH_EVAL = mode;
const policy = process.argv[3] ?? "baseline";
if (!["baseline", "human", "maia"].includes(policy)) throw new Error("Unknown policy");
process.env.VITE_SWINDLEFISH_CLOCK = policy === "baseline" ? "baseline" : "last3";
process.env.VITE_SWINDLEFISH_POLICY = policy;
await build({
  configFile: false,
  mode: study === "depth11" ? "trial" : "production",
  plugins: [maiaAssets()],
  build: {
    outDir: resolve(
      "../data/" + study + "/build-" + mode + (policy === "baseline" ? "" : "-" + policy),
    ),
    target: "es2022",
    rollupOptions: { input: resolve("bench/replay.html") },
  },
});
