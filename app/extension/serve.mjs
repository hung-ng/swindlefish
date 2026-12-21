// Loopback benchmark. Only explicitly listed assets and anonymous positions can be served.
import { createServer } from "node:http";
import { readFileSync, writeFileSync } from "node:fs";
import { randomUUID } from "node:crypto";

const root = "../data/extension/";
const assets = "../data/candidate/build/maia/";
const variants = ["maia", "original", "half", "weight8", "dynamic8"];
const common = new Set(["chess.js", "policy.mjs", "maia_v62.mjs", "ort.wasm.min.mjs",
  "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm", "worker.mjs", "worker3.mjs",
  "maia-1500.onnx"]);
const cases = readFileSync("../data/candidate/0.jsonl", "utf8").split("\n").slice(0, 51)
  .map((line) => {
    const { history, moves } = JSON.parse(line).x;
    return { history, moves };
  });
const token = randomUUID();
const port = 18742;
const server = createServer(async (req, res) => {
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("Cross-Origin-Opener-Policy", "same-origin");
  res.setHeader("Cross-Origin-Embedder-Policy", "require-corp");
  res.setHeader("Cross-Origin-Resource-Policy", "same-origin");
  const send = (mime, bytes) => {
    res.setHeader("Content-Type", mime);
    res.end(bytes);
  };
  const fail = () => { res.writeHead(404); res.end(); };
  if (!["127.0.0.1:" + port, "localhost:" + port].includes(req.headers.host)) return fail();
  if (req.method === "POST" && req.url === "/" + token) {
    if (req.headers.origin !== "http://" + req.headers.host) return fail();
    let body = "";
    for await (const chunk of req) {
      body += chunk;
      if (body.length > 24000) return fail();
    }
    try {
      const record = JSON.parse(body);
      const device = /iPhone/.test(record.ua) ? "ios" : "desktop";
      const file = root + device + "-" + randomUUID() + ".json";
      writeFileSync(file, JSON.stringify(record, null, 2), { flag: "wx" });
      console.log(file, record.runs.length, record.error ?? "complete");
      return send("text/plain", "saved");
    } catch { return fail(); }
  }
  if (req.method !== "GET") return fail();
  if (req.url === "/") return send("text/html", `<!doctype html>
    <html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Swindlefish · Local benchmark</title>
    <style>body{font:16px system-ui;margin:22px;background:#15202c;color:#eff5f9}h1{font-size:21px}
    pre{font:13px/1.6 ui-monospace,monospace;white-space:pre-wrap}</style>
    <h1>Swindlefish · Worker test</h1><output>Loading…</output><pre></pre>
    <script type="module" src="/bench.mjs" data-key="${token}"></script></html>`);
  if (req.url === "/bench.mjs") return send("text/javascript", readFileSync("extension/bench.mjs"));
  if (req.url === "/cases") return send("application/json", JSON.stringify(cases));
  const [, variant, name, ...rest] = req.url.split("/");
  if (!variants.includes(variant) || rest.length) return fail();
  if (name === "probe.mjs") return send("text/javascript", readFileSync("candidate/probe.mjs"));
  if (name === "maia3.onnx" && variant !== "maia") return send("application/octet-stream",
    readFileSync(variant === "original" ? assets + name : root + variant + ".onnx"));
  if (!common.has(name)) return fail();
  const type = name.endsWith(".wasm") ? "application/wasm" :
    name.endsWith(".onnx") ? "application/octet-stream" : "text/javascript";
  send(type, readFileSync(assets + name));
});
server.listen(port, "127.0.0.1", () => console.log("Ready", port));
