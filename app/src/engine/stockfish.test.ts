import { expect, it, vi } from "vitest";
import { ENGINE_ID } from "./cacheKey";
import { Engine } from "./stockfish";

it("sets the cached evaluator before the worker begins its first search", async () => {
  const sent: string[] = [];
  class EngineWorker extends EventTarget {
    postMessage(command: string) {
      sent.push(command);
      const reply =
        command === "uci"
          ? "uciok"
          : command === "isready"
            ? "readyok"
            : command.startsWith("go depth")
              ? "bestmove e2e4"
              : null;
      if (reply)
        queueMicrotask(() => this.dispatchEvent(new MessageEvent("message", { data: reply })));
    }
    terminate() {}
  }
  vi.stubGlobal("Worker", EngineWorker);
  try {
    const engine = new Engine();
    try {
      await engine.analyse("8/1k6/8/8/8/8/2K5/8 w - - 0 1");
      expect(ENGINE_ID).toContain("sf16-classical/");
      expect(sent.slice(0, 4)).toEqual([
        "uci",
        "setoption name Use NNUE value false",
        "setoption name MultiPV value 20",
        "isready",
      ]);
      expect(sent.at(-1)).toBe("go depth 12");
    } finally {
      engine.dispose();
    }
  } finally {
    vi.unstubAllGlobals();
  }
});
