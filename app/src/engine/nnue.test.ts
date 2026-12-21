import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ENGINE_ID } from "./cacheKey";
import { EngineFailure } from "./failure";
import { networkUrl } from "./evaluator";
import { defaultPoolPlan, Engine, readThrough } from "./stockfish";
import { MemoryCacheStore } from "./cacheStore";

vi.mock("./evaluator", () => ({ USE_NNUE: true, SEARCH_DEPTH: 12, networkUrl: vi.fn() }));

class FakeWorker extends EventTarget {
  commands: string[] = [];
  terminate = vi.fn();
  loaded = true;
  boot = true;
  activation = "info string NNUE evaluation enabled.";

  reply(data: string) {
    this.dispatchEvent(new MessageEvent("message", { data }));
  }

  postMessage(command: string) {
    this.commands.push(command);
    if (command === "uci" && this.boot) this.reply("uciok");
    if (command.startsWith("setoption name EvalFile") && this.loaded) {
      this.reply("Load eval file success: 1");
    }
    if (command === "isready") this.reply("readyok");
    if (command.startsWith("go ")) {
      this.reply(this.activation);
      this.reply(`info depth ${command.split(" ").at(-1)} multipv 1 score cp 40 pv e2e4 d7d5`);
      this.reply("bestmove e2e4");
    }
  }
}

describe("Stockfish NNUE", () => {
  let worker: FakeWorker;
  beforeEach(() => {
    worker = new FakeWorker();
    vi.stubGlobal(
      "Worker",
      class {
        constructor() {
          return worker;
        }
      },
    );
    vi.mocked(networkUrl).mockResolvedValue("https://example.org/model.nnue");
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("loads the network before enabling it and limits worker memory", async () => {
    const engine = new Engine(8);
    expect(engine.threads).toBe(1);
    expect(defaultPoolPlan().engines).toBeLessThanOrEqual(2);
    expect(ENGINE_ID).toContain("nnue-5af11540bbfe");
    expect((await engine.analyse("fen", 1))[0].evalCp).toBe(40);
    expect(worker.commands.at(-1)).toBe("go depth 12");
    expect(worker.commands.slice(0, 4)).toEqual([
      "uci",
      "setoption name Hash value 16",
      "setoption name EvalFile value https://example.org/model.nnue",
      "setoption name Use NNUE value true",
    ]);
    worker.activation = "";
    await expect(engine.analyse("fen", 1)).rejects.toThrow(/confirmation/);
    engine.dispose();
    expect(worker.terminate).toHaveBeenCalledTimes(1);
  });

  it("rejects readyok when the weight file failed to load", async () => {
    worker.loaded = false;
    const engine = new Engine();
    await expect(engine.analyse("fen")).rejects.toThrow(/could not load/);
    await expect(engine.analyse("retry")).rejects.toBeInstanceOf(EngineFailure);
    expect(worker.terminate).toHaveBeenCalledOnce();
    expect(worker.commands.some((c) => c.startsWith("go "))).toBe(false);
  });

  it("leaves the cache empty if Stockfish falls back to classical", async () => {
    worker.activation = "info string classical evaluation enabled.";
    const engine = new Engine();
    const store = new MemoryCacheStore();
    const save = vi.spyOn(store, "set");
    await expect(readThrough(store, "fen", 1, () => engine.analyse("fen", 1))).rejects.toThrow(
      /activate/,
    );
    expect(save).not.toHaveBeenCalled();
  });

  it("terminates the worker when the URL import fails", async () => {
    vi.mocked(networkUrl).mockRejectedValueOnce(new Error("Missing chunk"));
    const engine = new Engine();
    await expect(engine.analyse("fen")).rejects.toThrow(/Missing chunk/);
    expect(worker.terminate).toHaveBeenCalledOnce();
  });

  it("releases queued searches on a startup timeout", async () => {
    vi.useFakeTimers();
    worker.boot = false;
    const engine = new Engine();
    const first = expect(engine.analyse("fen")).rejects.toThrow(/timed out/);
    const second = expect(engine.analyse("other")).rejects.toThrow(/timed out/);
    await vi.advanceTimersByTimeAsync(120001);
    await Promise.all([first, second]);
    expect(worker.terminate).toHaveBeenCalledOnce();
  });
});
