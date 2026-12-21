// Private trial only. Apply the three integration points in memory to preserve the December sources.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { build, preview } from "vite";

const forecast = resolve("src/model/forecastV5.ts");
const pipeline = resolve("src/review/pipeline.ts");
const lazy = resolve("src/review/lazy.ts");

function once(code, from, to) {
  if (code.split(from).length !== 2) throw new Error("Review the private integration at " + from);
  return code.replace(from, to);
}

export function integration() {
  const seen = new Set();
  return {
    name: "private-forecast",
    enforce: "pre",
    transform(code, id) {
      if (![forecast, pipeline, lazy].includes(id)) return;
      seen.add(id);
      if (id === forecast) {
        const logit = "calibratedLogit(baseLogit, x, Array.isArray(c) ? undefined : c.correction)";
        const source = once(code, logit, logit + " + clockOffset(version, input.site, x)");
        return 'import { clockOffset } from "../../candidate/calibration";\n' + source;
      }
      const i = id === pipeline ? "i" : "index";
      code = once(code, '"../model/movePrediction"', '"../../candidate/bridge"');
      code = once(code,
        "prefetchMovePolicy(stateFens[" + i + "], playerIsWhite ? game.whiteRating : game.blackRating)",
        "prefetchMovePolicy(game, " + i + ")",
      );
      return id === pipeline
        ? once(code, "movePrediction(input, candidates)", "movePrediction(input, candidates, game, i)")
        : code;
    },
    buildEnd(error) {
      if (!error && seen.size !== 3) throw new Error("Missing private integration");
    },
  };
}

export function trialEnv() {
  Object.assign(process.env, {
    VITE_SWINDLEFISH_CURVE: "v6.1",
    VITE_SWINDLEFISH_CLOCK: "last3",
    VITE_SWINDLEFISH_POLICY: "maia",
    VITE_SWINDLEFISH_EVAL: "classical",
  });
}

if (process.argv[1] === import.meta.filename) {
  trialEnv();
  const bench = process.argv[2] === "bench";
  const outDir = resolve("../data/candidate/" + (bench ? "bench" : "build"));
  await build({
    mode: "trial",
    plugins: [integration(), {
      name: "candidate-assets",
      transformIndexHtml(html) {
        return html.replace("Swindlefish: Practical Review", "Swindlefish · Private candidate")
          .replace("<body>", '<body><div style="background:#593f0f;color:white;text-align:center;padding:4px">Private candidate · Maia-3 and clock study</div>');
      },
      generateBundle() {
        if (bench) {
          const cases = readFileSync("../data/candidate/0.jsonl", "utf8").split("\n").slice(0, 101)
            .map((line) => {
              const { history, moves } = JSON.parse(line).x;
              return { history, moves };
            });
          this.emitFile({ type: "asset", fileName: "cases.json", source: JSON.stringify(cases) });
          this.emitFile({ type: "asset", fileName: "maia/probe.mjs", source: readFileSync("candidate/probe.mjs") });
        }
        for (const name of ["worker3.mjs", "policy.mjs", "maia3.onnx"]) {
          const dir = name.endsWith(".onnx") ? "../data/candidate/" : "candidate/";
          this.emitFile({ type: "asset", fileName: "maia/" + name, source: readFileSync(dir + name) });
        }
      },
    }],
    build: {
      outDir, emptyOutDir: true,
      ...(bench && { rollupOptions: { input: resolve("candidate/bench.html") } }),
    },
  });
  if (bench) {
    const server = await preview({
      mode: "trial", build: { outDir },
      preview: { host: "127.0.0.1", port: 18726, strictPort: true, headers: { "Cache-Control": "no-store" } },
    });
    server.printUrls();
  }
}
