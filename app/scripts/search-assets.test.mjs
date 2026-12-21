import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { build, loadConfigFromFile, loadEnv } from "vite";

const root = fileURLToPath(new URL("../", import.meta.url));
const network = "5af11540bbfefcb54e38c5dd000cab4b469dfa7599a1d55be5d2722c20a8929b";

test("private Maia and quick reviews stay separate from the public build", async () => {
  const key = "VITE_SWINDLEFISH_EVAL";
  const policy = "VITE_SWINDLEFISH_POLICY";
  const oldPolicy = process.env[policy];
  const previous = process.env[key];
  async function output(mode) {
    const { config } = await loadConfigFromFile(
      { command: "build", mode }, join(root, "vite.config.ts"),
    );
    return config.build.outDir;
  }
  try {
    delete process.env[key];
    assert.equal(loadEnv("trial", root)[key], "classical");
    assert.equal(await output("trial"), "../data/trial");
    process.env[key] = "nnue";
    assert.equal(await output("trial"), "../data/trial-nnue");
    process.env[key] = "nnue11";
    assert.equal(await output("trial"), "../data/trial-nnue11");
    process.env[policy] = "maia";
    assert.equal(await output("production"), "../data/trial-nnue11");
    process.env[policy] = "baseline";
    assert.equal(await output("production"), "dist");
  } finally {
    if (previous === undefined) delete process.env[key];
    else process.env[key] = previous;
    if (oldPolicy === undefined) delete process.env[policy];
    else process.env[policy] = oldPolicy;
  }
});

for (const mode of ["classical", "nnue", "nnue11"]) {
  test(`Stockfish assets for ${mode}`, async () => {
    // A runtime branch alone can leave a 40 MB network in classical builds.
    const { output } = await build({
      root,
      configFile: false,
      logLevel: "silent",
      define: { "import.meta.env.VITE_SWINDLEFISH_EVAL": JSON.stringify(mode) },
      build: {
        write: false,
        target: "es2022",
        rollupOptions: {
          input: join(root, "src/engine/stockfish.ts"),
          preserveEntrySignatures: "strict",
        },
      },
    });
    const nets = output.filter((item) => item.fileName.endsWith(".nnue"));
    assert.equal(nets.length, mode === "classical" ? 0 : 1);
    if (nets.length) assert.equal(createHash("sha256").update(nets[0].source).digest("hex"), network);
  });
}
