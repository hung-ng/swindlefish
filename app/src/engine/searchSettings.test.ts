import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  vi.resetModules();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("Stockfish trial settings", () => {
  it("issues a real depth-11 command and requests the network for the fast trial", async () => {
    vi.stubEnv("VITE_SWINDLEFISH_EVAL", "nnue11");
    const evaluator = await import("./evaluator");
    const url = vi
      .spyOn(evaluator, "networkUrl")
      .mockResolvedValue("https://example.org/model.nnue");
    const commands: string[] = [];
    vi.stubGlobal(
      "Worker",
      class extends EventTarget {
        terminate() {}
        postMessage(cmd: string) {
          commands.push(cmd);
          const reply = (data: string) => this.dispatchEvent(new MessageEvent("message", { data }));
          if (cmd === "uci") reply("uciok");
          if (cmd.startsWith("setoption name EvalFile")) reply("Load eval file success: 1");
          if (cmd === "isready") reply("readyok");
          if (cmd.startsWith("go ")) {
            reply("info string NNUE evaluation enabled.");
            reply("info depth 11 multipv 1 score cp 40 pv e2e4");
            reply("bestmove e2e4");
          }
        }
      },
    );
    const { Engine } = await import("./stockfish");
    const engine = new Engine();
    try {
      await engine.analyse("fen");
      expect(url).toHaveBeenCalledOnce();
      expect(commands).toContain("setoption name Use NNUE value true");
      expect(commands).toContain("setoption name MultiPV value 20");
      expect(commands.at(-1)).toBe("go depth 11");
    } finally {
      engine.dispose();
      url.mockRestore();
    }
  });

  it.each([
    ["classical", false, 12],
    ["nnue", true, 12],
    ["nnue11", true, 11],
    ["11", false, 12],
    ["unknown", false, 12],
  ] as const)("pairs %s with its network and cache", async (mode, network, depth) => {
    vi.stubEnv("VITE_SWINDLEFISH_EVAL", mode);
    const { USE_NNUE } = await import("./evaluator");
    const { SEARCH_DEPTH, MULTI_PV } = await import("./uci");
    const { ENGINE_ID, cacheKey } = await import("./cacheKey");
    const kind = network ? "nnue-5af11540bbfe" : "classical";
    expect(ENGINE_ID).toBe(`sf16-${kind}/d${depth}/schema3`);
    expect(cacheKey("fen", 1)).not.toBe(cacheKey("fen", 20));
    expect(USE_NNUE).toBe(network);
    expect(SEARCH_DEPTH).toBe(depth);
    expect(MULTI_PV).toBe(20);
  });
});
