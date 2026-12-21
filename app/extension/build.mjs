// Assemble the follow-up outside both the public and frozen trial builds.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { build, preview } from "vite";
import { integration, trialEnv } from "../candidate/build.mjs";

const [variant = "dynamic8", command] = process.argv.slice(2);
assert.ok(["half", "weight8", "dynamic8"].includes(variant));
assert.ok(command === undefined || command === "smoke");
const smoke = command === "smoke";
const outDir = resolve("../data/extension/" + (smoke ? "review" : "build-" + variant));
const { params } = JSON.parse(readFileSync("../docs/extension-clocks.json", "utf8"));
const [offset, own, other] = params.pooled;
assert.ok(offset === 1 && own < 0 && own >= -1 && other > 0 && other <= 1);
assert.equal(params.pooled.length, 3);
let applied = false;
trialEnv();
await build({
  mode: "trial",
  plugins: [integration(), {
    name: "smaller-private-policy",
    enforce: "pre",
    transform(code, id) {
      if (id !== resolve("candidate/calibration.ts")) return;
      const pattern = /export const slopes = (\[.*?\]);/g;
      const matches = [...code.matchAll(pattern)];
      assert.equal(matches.length, 1);
      assert.deepEqual(JSON.parse(matches[0][1]), params.fixed.slice(1));
      applied = true;
      return code.replace(pattern, "export const slopes = " + JSON.stringify([own, other]) + ";");
    },
    transformIndexHtml(html) {
      return html.replace("Swindlefish: Practical Review", "Swindlefish · Private test")
        .replace("<body>", '<body><div style="background:#593f0f;color:white;text-align:center;padding:4px">' +
          'Private test · Maia-3 ' + variant + ' · Shared clock adjustment</div>');
    },
    generateBundle() {
      assert.ok(applied);
      for (const file of ["worker3.mjs", "policy.mjs", "maia3.onnx"]) {
        const source = file.endsWith(".onnx") ? "../data/extension/" + variant + ".onnx" : "candidate/" + file;
        this.emitFile({ type: "asset", fileName: "maia/" + file, source: readFileSync(source) });
      }
    },
  }],
  build: {
    outDir, emptyOutDir: true,
    ...(smoke && { rollupOptions: { input: resolve("extension/review.html") } }),
  },
});
if (smoke) {
  const server = await preview({
    mode: "trial", build: { outDir },
    preview: { host: "127.0.0.1", port: 18743, strictPort: true, headers: { "Cache-Control": "no-store" } },
  });
  server.printUrls();
}
