import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import test from "node:test";
import { maiaAssets } from "../../app/maia/assets.mjs";

test("standard and compact builds need no Maia files", () => {
  for (const policy of [undefined, "human"]) {
    const plugin = maiaAssets();
    plugin.configResolved({ env: { VITE_SWINDLEFISH_POLICY: policy } });
    plugin.configureServer({});
    plugin.generateBundle();
  }
});

test("private builds expose only the worker dependencies and model bands", (t) => {
  const parent = mkdtempSync(join(tmpdir(), "maia-build-"));
  t.after(() => rmSync(parent, { recursive: true, force: true }));
  const plugin = maiaAssets();
  const config = {
    root: join(parent, "app"),
    env: { VITE_SWINDLEFISH_POLICY: "maia" },
    base: "/review/",
  };
  assert.throws(() => plugin.configResolved(config), /Missing worker.mjs/);
  for (const outDir of ["dist", "./dist/private", join(config.root, "dist")]) {
    assert.throws(
      () => plugin.configResolved({ ...config, command: "build", build: { outDir } }),
      /Keep Maia files out of dist/,
    );
  }
  const cache = "data/v62/maia/";
  const runtime = cache + "node_modules/onnxruntime-web/dist/";
  for (const relative of [
    "app/maia/worker.mjs",
    "research/scripts/maia_v62.mjs",
    "app/node_modules/chess.js/dist/esm/chess.js",
    runtime + "ort.wasm.min.mjs",
    runtime + "ort-wasm-simd-threaded.mjs",
    runtime + "ort-wasm-simd-threaded.wasm",
    ...Array.from({ length: 9 }, (_, i) => cache + "maia-" + (1100 + 100 * i) + ".onnx"),
    cache + "private.json",
    cache + "maia-2000.onnx",
  ]) {
    const path = join(parent, relative);
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, relative);
  }
  plugin.configResolved(config);
  const assets = [];
  plugin.generateBundle.call({ emitFile: (file) => assets.push(file.fileName) });
  assert.equal(assets.length, 15);
  assert.ok(assets.includes("maia/maia-1100.onnx"));
  assert.ok(assets.includes("maia/maia-1900.onnx"));
  assert.ok(assets.every((name) => name.startsWith("maia/") && !/private|2000/.test(name)));
  let serve;
  plugin.configureServer({
    middlewares: {
      use: (handler) => {
        serve = handler;
      },
    },
  });
  const fetch = (url) => {
    const headers = {};
    let body;
    serve(
      { url },
      {
        setHeader(k, v) {
          headers[k] = v;
        },
        end(bytes) {
          body = String(bytes);
        },
      },
      () => {
        body = "next";
      },
    );
    return [body, headers["Content-Type"]];
  };
  assert.deepEqual(fetch("/review/maia/worker.mjs?v=2"), [
    "app/maia/worker.mjs",
    "text/javascript",
  ]);
  assert.deepEqual(fetch("/review/maia/maia-1500.onnx"), [
    cache + "maia-1500.onnx",
    "application/octet-stream",
  ]);
  assert.equal(fetch("/review/maia/ort-wasm-simd-threaded.wasm")[1], "application/wasm");
  for (const path of ["private.json", "maia-2000.onnx", "../private.json", "%2e%2e/private.json"]) {
    assert.equal(fetch("/review/maia/" + path)[0], "next");
  }
});
