import { MULTI_PV, SEARCH_DEPTH, parseInfoLine } from "./uci";

export interface Candidate {
  uci: string;
  /** Side-to-move view, centipawns. */
  evalCp: number;
  /** 1 = engine's first choice. */
  rank: number;
}

/**
 * Stockfish WASM behind a promise-based interface.
 *
 * One search at a time, queued: the engine is a single stateful process and
 * interleaving `position`/`go` commands from concurrent callers corrupts both
 * searches.
 *
 * Measured cost at depth 12 / multipv 20 in a WKWebView, single-threaded build:
 * ~4.6s for a quiet middlegame position, ~63s for the start position (a 20-way
 * search from the opening is the worst case there is). Plan 013 §6 budgeted
 * 1–3s, which is optimistic — a 40-move game is minutes of analysis, so the UI
 * must analyse lazily and show progress rather than block on the whole game.
 */
export class Engine {
  private worker: Worker;
  private queue: Promise<unknown> = Promise.resolve();
  private ready: Promise<void>;

  constructor() {
    // Single-threaded classic worker. Not `type: "module"` — the stockfish.js
    // builds are classic scripts. Not a threaded build — those require COOP/COEP
    // cross-origin isolation, which a static host may not serve.
    //
    // Loaded as a Worker the script self-bootstraps: it installs its own
    // onmessage/postMessage bridge and reads the .wasm location from its URL
    // hash, defaulting to a bare relative filename. That default resolves to a
    // path Vite never emits (the assets are content-hashed), and a dev server
    // answers it with the SPA fallback — so the engine receives HTML and dies on
    // "WebAssembly.Module doesn't parse at byte 0". Hence the explicit URL.
    //
    // The hash carries the wasm URL *only*. Do not append ",worker": that suffix
    // is the bundle's own "already bootstrapped" flag, used when it spawns nested
    // workers, and its top-level guard reads
    //   "worker" === self.location.hash.split(",")[1]
    // to *skip* initialisation. Setting it makes the worker load, report no
    // error, and silently never respond.
    const engineUrl = new URL(
      "stockfish/src/stockfish-nnue-16-single.js",
      import.meta.url,
    );
    const wasmUrl = new URL(
      "stockfish/src/stockfish-nnue-16-single.wasm",
      import.meta.url,
    );
    engineUrl.hash = encodeURIComponent(wasmUrl.href);
    this.worker = new Worker(engineUrl);
    this.ready = this.handshake();
  }

  private send(command: string): void {
    this.worker.postMessage(command);
  }

  private handshake(): Promise<void> {
    return new Promise((resolve) => {
      const onMessage = (event: MessageEvent) => {
        const line = String(event.data);
        if (line === "uciok") {
          this.send(`setoption name MultiPV value ${MULTI_PV}`);
          this.send("isready");
        } else if (line === "readyok") {
          this.worker.removeEventListener("message", onMessage);
          resolve();
        }
      };
      this.worker.addEventListener("message", onMessage);
      this.send("uci");
    });
  }

  /**
   * Top candidates for a position, best first.
   *
   * Only the deepest info line seen per multipv slot is kept: the engine reports
   * every iteration, and shallow lines would otherwise overwrite deep ones.
   */
  analyse(fen: string): Promise<Candidate[]> {
    const run = async (): Promise<Candidate[]> => {
      await this.ready;
      return new Promise<Candidate[]>((resolve) => {
        const best = new Map<number, { evalCp: number; uci: string; depth: number }>();

        const onMessage = (event: MessageEvent) => {
          const line = String(event.data);
          const info = parseInfoLine(line);
          if (info) {
            const existing = best.get(info.multipv);
            if (!existing || info.depth >= existing.depth) {
              best.set(info.multipv, {
                evalCp: info.evalCp,
                uci: info.uci,
                depth: info.depth,
              });
            }
            return;
          }
          if (line.startsWith("bestmove")) {
            this.worker.removeEventListener("message", onMessage);
            const candidates = [...best.entries()]
              .sort((a, b) => a[0] - b[0])
              .map(([rank, entry]) => ({ uci: entry.uci, evalCp: entry.evalCp, rank }));
            resolve(candidates);
          }
        };

        this.worker.addEventListener("message", onMessage);
        this.send(`position fen ${fen}`);
        this.send(`go depth ${SEARCH_DEPTH}`);
      });
    };

    const result = this.queue.then(run, run);
    this.queue = result.catch(() => undefined);
    return result;
  }

  dispose(): void {
    this.worker.terminate();
  }
}
