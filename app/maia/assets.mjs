import { readFileSync } from "node:fs";
import { resolve, sep } from "node:path";

// The local research cache also contains private games. Only serve these exact files.
export function maiaAssets() {
  let files;
  let base;
  return {
    name: "maia-local-assets",
    configResolved(config) {
      if (config.env.VITE_SWINDLEFISH_POLICY !== "maia") return;
      base = config.base;
      const root = config.root;
      if (config.command === "build") {
        const out = resolve(root, config.build.outDir);
        const dist = resolve(root, "dist");
        if (out === dist || out.startsWith(dist + sep)) {
          throw new Error("Keep Maia files out of dist. Use npm run build:trial.");
        }
      }
      const cache = resolve(root, "../data/v62/maia");
      const runtime = resolve(cache, "node_modules/onnxruntime-web/dist");
      const paths = {
        "worker.mjs": resolve(root, "maia/worker.mjs"),
        "maia_v62.mjs": resolve(root, "../research/scripts/maia_v62.mjs"),
        "chess.js": resolve(root, "node_modules/chess.js/dist/esm/chess.js"),
      };
      for (const name of [
        "ort.wasm.min.mjs",
        "ort-wasm-simd-threaded.mjs",
        "ort-wasm-simd-threaded.wasm",
      ]) {
        paths[name] = resolve(runtime, name);
      }
      for (let elo = 1100; elo <= 1900; elo += 100) {
        const name = "maia-" + elo + ".onnx";
        paths[name] = resolve(cache, name);
      }
      files = new Map();
      for (const [name, path] of Object.entries(paths)) {
        try {
          files.set("maia/" + name, readFileSync(path));
        } catch (cause) {
          throw new Error(
            "Missing " + name + ". See docs/v62-maia.md for local model preparation.",
            { cause },
          );
        }
      }
    },
    configureServer(server) {
      if (!files) return;
      server.middlewares.use((req, res, next) => {
        const url = req.url?.split("?")[0] ?? "";
        if (!url.startsWith(base + "maia/")) return next();
        const name = url.slice(base.length);
        const file = files.get(name);
        if (!file) return next();
        res.setHeader(
          "Content-Type",
          name.endsWith(".wasm")
            ? "application/wasm"
            : name.endsWith(".onnx")
              ? "application/octet-stream"
              : "text/javascript",
        );
        res.setHeader("Cache-Control", "no-store");
        res.end(file);
      });
    },
    generateBundle() {
      if (!files) return;
      for (const [fileName, source] of files) this.emitFile({ type: "asset", fileName, source });
    },
  };
}
