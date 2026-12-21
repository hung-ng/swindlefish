import { networkUrl, USE_NNUE } from "./evaluator";
import { EngineFailure } from "./failure";
import { cacheKey } from "./cacheKey";
import { MemoryCacheStore, type CacheStore } from "./cacheStore";
import {
  PriorityLeasePool,
  type SearchPriority,
} from "./priorityLeasePool";
import { MULTI_PV, SEARCH_DEPTH, parseInfoLine } from "./uci";

export interface Candidate {
  uci: string;
  /** Complete principal variation, beginning with `uci`. */
  pv: string[];
  /** Side-to-move view, centipawns. Mate is collapsed to +/-MATE_CP. */
  evalCp: number;
  /** Whether `evalCp` came from a mate score rather than a centipawn one. */
  isMate: boolean;
  mateMoves?: number;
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
/**
 * Can this page run the multi-threaded engine build?
 *
 * The threaded build needs `SharedArrayBuffer`, which browsers only expose to
 * cross-origin-isolated pages — i.e. ones served with
 *   Cross-Origin-Opener-Policy: same-origin
 *   Cross-Origin-Embedder-Policy: require-corp
 * A host that does not send those headers gets the single-threaded build and a
 * working review, just a slower one. Checked at runtime rather than assumed
 * either way, because it is a property of the deployment, not of the code.
 */
export function threadsAvailable(): boolean {
  return (
    typeof SharedArrayBuffer !== "undefined" && globalThis.crossOriginIsolated === true
  );
}

export class Engine {
  private worker: Worker;
  private queue: Promise<unknown> = Promise.resolve();
  private ready: Promise<void>;
  private stopped: Error | null = null;
  private cancel?: (error: Error) => void;
  /** Threads this engine was told to use; 1 for the single-threaded build. */
  readonly threads: number;
  /** MultiPV currently set on the engine, so it is only re-sent when it changes. */
  private currentMultiPv = MULTI_PV;

  /**
   * @param threads Search threads for this engine. Values above 1 require a
   *   cross-origin-isolated page and silently fall back to the single-threaded
   *   build when that is unavailable.
   */
  constructor(threads = 1) {
    const wantsThreads = !USE_NNUE && threads > 1 && threadsAvailable();
    this.threads = wantsThreads ? threads : 1;

    // Classic worker, not `type: "module"` — the stockfish.js builds are classic
    // scripts.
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
    // Both builds are named as static literals: Vite resolves `new URL(...,
    // import.meta.url)` at build time to emit the asset, and a template literal
    // here is instead parsed as a glob and fails the build.
    const engineUrl = wantsThreads
      ? new URL("stockfish/src/stockfish-nnue-16.js", import.meta.url)
      : new URL("stockfish/src/stockfish-nnue-16-single.js", import.meta.url);
    const wasmUrl = wantsThreads
      ? new URL("stockfish/src/stockfish-nnue-16.wasm", import.meta.url)
      : new URL("stockfish/src/stockfish-nnue-16-single.wasm", import.meta.url);
    engineUrl.hash = encodeURIComponent(wasmUrl.href);
    this.worker = new Worker(engineUrl);
    this.worker.addEventListener("error", (event) =>
      this.stop(new Error(event.message || "Stockfish worker failed.")),
    );
    // A pool may finish startup before the first request. Store a failure
    // for that request and every queued one without an unhandled rejection.
    this.ready = this.handshake().catch((error: Error) => this.stop(error));
  }

  private send(command: string): void {
    this.worker.postMessage(command);
  }

  private stop(error: Error): void {
    if (this.stopped) return;
    this.stopped = new EngineFailure(error.message, { cause: error });
    this.worker.terminate();
    this.cancel?.(this.stopped);
  }

  private async handshake(): Promise<void> {
    const net = USE_NNUE ? await networkUrl() : null;
    if (this.stopped) throw this.stopped;
    return new Promise((resolve, reject) => {
      let loaded = false;
      const timeout = setTimeout(() => this.stop(new Error("Stockfish startup timed out.")), 120000);
      const done = () => {
        clearTimeout(timeout);
        this.cancel = undefined;
        this.worker.removeEventListener("message", onMessage);
      };
      this.cancel = (error) => {
        done();
        reject(error);
      };
      const onMessage = (event: MessageEvent) => {
        const line = String(event.data);
        if (line === "uciok") {
          if (this.threads > 1) this.send(`setoption name Threads value ${this.threads}`);
          if (net) {
            this.send("setoption name Hash value 16");
            this.send(`setoption name EvalFile value ${net}`);
          }
          this.send(`setoption name Use NNUE value ${USE_NNUE}`);
          this.send(`setoption name MultiPV value ${MULTI_PV}`);
          this.send("isready");
        } else if (line === "Load eval file success: 1") {
          loaded = true;
        } else if (line === "readyok") {
          if (net && !loaded) {
            this.stop(new Error("Stockfish could not load the NNUE network."));
            return;
          }
          done();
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
  analyse(
    fen: string,
    multipv: number = MULTI_PV,
    _priority: SearchPriority = "background",
  ): Promise<Candidate[]> {
    const run = async (): Promise<Candidate[]> => {
      await this.ready;
      if (this.stopped) throw this.stopped;
      if (multipv !== this.currentMultiPv) {
        this.send(`setoption name MultiPV value ${multipv}`);
        this.currentMultiPv = multipv;
      }
      return new Promise<Candidate[]>((resolve, reject) => {
        let activated = false;
        this.cancel = (error) => {
          this.worker.removeEventListener("message", onMessage);
          this.cancel = undefined;
          reject(error);
        };
        const best = new Map<
          number,
          { evalCp: number; isMate: boolean; mateMoves?: number; uci: string; pv: string[]; depth: number }
        >();

        const onMessage = (event: MessageEvent) => {
          const line = String(event.data);
          if (USE_NNUE) {
            if (line === "info string NNUE evaluation enabled.") activated = true;
            if (line.includes("classical evaluation enabled") || line.includes("not loaded successfully")) {
              this.stop(new Error("Stockfish did not activate NNUE."));
              return;
            }
          }
          const info = parseInfoLine(line);
          if (info) {
            const existing = best.get(info.multipv);
            if (!existing || info.depth >= existing.depth) {
              best.set(info.multipv, {
                evalCp: info.evalCp,
                isMate: info.isMate,
                mateMoves: info.mateMoves,
                uci: info.uci,
                pv: info.pv,
                depth: info.depth,
              });
            }
            return;
          }
          if (line.startsWith("bestmove")) {
            if (USE_NNUE && !activated) {
              this.stop(new Error("Missing Stockfish NNUE confirmation."));
              return;
            }
            this.cancel = undefined;
            this.worker.removeEventListener("message", onMessage);
            const candidates = [...best.entries()]
              .sort((a, b) => a[0] - b[0])
              .map(([rank, entry]) => ({
                uci: entry.uci,
                pv: entry.pv,
                evalCp: entry.evalCp,
                isMate: entry.isMate,
                mateMoves: entry.mateMoves,
                rank,
              }));
            resolve(candidates);
          }
        };

        this.worker.addEventListener("message", onMessage);
        // Discard the transposition table before every search.
        //
        // Without this a search inherits whatever the previous one left behind,
        // so the same position returns different evals depending on which plies
        // this engine happened to visit first — measured at ~5cp mean, 21cp max,
        // with the engine's top choice reordering among near-equal candidates in
        // 9 of 30 positions. That never moved `k` (0 of 30, and the narrow badge
        // likewise), so it was not a correctness bug in the badge. It did make a
        // review depend on its own analysis order, which differs between Lichess
        // (`analysisOrder`) and chess.com (`playerFirstOrder`), and it is what
        // makes results cacheable across games at all: a cached entry is only
        // reusable if it does not depend on the history of the engine that
        // produced it.
        this.send("ucinewgame");
        this.send(`position fen ${fen}`);
        this.send(`go depth ${SEARCH_DEPTH}`);
      });
    };

    const result = this.queue.then(run, run);
    this.queue = result.catch(() => undefined);
    return result;
  }

  dispose(): void {
    this.stop(new Error("Stockfish worker was disposed."));
  }
}

/**
 * How many engines to run alongside each other.
 *
 * One per core. Two things that sound like they should force a lower number,
 * measured on an 8-core machine (6 performance + 2 efficiency) and found not to:
 *
 * - *Reserving a core for the UI.* Unnecessary — the searches run in workers and
 *   the main thread only wakes to re-render between them. Frame gaps at 8
 *   engines were indistinguishable from 6 (median 8.3ms, worst 12ms, against a
 *   16.7ms budget for 60fps).
 * - *Efficiency cores dragging.* Scaling stayed near-linear through the whole
 *   range: 1.96x at 2, 3.84x at 4, 5.68x at 6, 7.32x at 8.
 *
 * Capped at 12 only to bound the memory of very wide machines: each engine is a
 * separate wasm instance with its own transposition table, and the review is not
 * the only thing on the user's system.
 */
export function defaultPoolSize(): number {
  const cores = globalThis.navigator?.hardwareConcurrency ?? 4;
  return Math.max(1, Math.min(12, cores));
}

/**
 * Engines, and threads each, for the machine this is running on.
 *
 * Cores are *divided* between the two, never multiplied: a threaded engine
 * spawns nested workers of its own, so N engines at M threads occupies N×M
 * cores.
 *
 * Two threads per engine, measured rather than reasoned. The intuition that
 * position-level parallelism should dominate — many independent positions, no
 * shared memory, no search-tree synchronisation — predicts one thread each and
 * is wrong. Across 23 positions on an 8-core machine, each config on a fresh
 * page:
 *
 *   4 engines x 2 threads   8.7s   377ms/pos   <- best
 *   8 engines x 1 thread   13.0s   564ms/pos
 *   2 engines x 4 threads  13.7s   597ms/pos
 *
 * The likely reason is that eight single-threaded wasm instances contend on
 * memory bandwidth in a way four do not, and that a 20-way multipv search
 * parallelises well internally. Four threads each loses the position-level
 * parallelism without buying enough back.
 *
 * Without cross-origin isolation none of this is reachable and the pool falls
 * back to one engine per core, single-threaded.
 */
export function defaultPoolPlan(): { engines: number; threadsEach: number } {
  const cores = Math.max(1, globalThis.navigator?.hardwareConcurrency ?? 4);
  if (USE_NNUE) return { engines: Math.min(2, cores), threadsEach: 1 };
  if (import.meta.env.MODE === "trial" || !threadsAvailable()) {
    return { engines: defaultPoolSize(), threadsEach: 1 };
  }

  const threadsEach = cores >= 4 ? 2 : 1;
  const engines = Math.max(1, Math.min(12, Math.floor(cores / threadsEach)));
  return { engines, threadsEach };
}

/**
 * Serve a search from the store, or run and store it.
 *
 * Extracted as a free function so it can be tested without constructing an
 * `EnginePool`, which builds real `Worker`s that vitest's node environment does
 * not provide — the same reason `pool.test.ts` exercises scheduling against
 * fakes.
 *
 * Storage is best-effort in both directions. A read that throws is a miss, and a
 * write that throws is dropped: IndexedDB can be blocked by private browsing or
 * fail on quota, and neither is a reason to fail a review. The cost of a lost
 * entry is one repeated search.
 *
 * A rejected search is never stored, matching the in-memory behaviour this
 * replaces — otherwise one transient failure would poison the position for every
 * later session, not just this one.
 */
export async function readThrough(
  store: CacheStore,
  fen: string,
  multipv: number,
  search: () => Promise<Candidate[]>,
  threads = 1,
): Promise<Candidate[]> {
  const key = cacheKey(fen, multipv, threads);

  try {
    const hit = await store.get(key);
    if (hit) return hit;
  } catch {
    // Treated as a miss.
  }

  const value = await search();

  try {
    await store.set(key, value);
  } catch {
    // Dropped; the result is still returned.
  }

  return value;
}

/**
 * Several engines searching different positions at once.
 *
 * Positions in a review are independent — each `analyse` is a fresh
 * `position fen` plus `go depth`, with no state carried between them — so they
 * can be spread across processes without changing any single result. The
 * searches this issues are identical to the serial ones: same depth, same
 * multipv, same parsing. Only how many run at a time changes, which is what
 * keeps the narrowness badge attached to the evidence in plan 013 §3b (`k` is a
 * count over one position's candidate list, and no position's list moves).
 *
 * Each engine keeps its own internal queue, so the one-search-at-a-time
 * invariant still holds per process; this only decides which engine gets the
 * next position.
 */
export class EnginePool {
  private engines: Engine[];
  private leases: PriorityLeasePool<Engine>;
  /**
   * Searches currently running, keyed by cache key.
   *
   * Holds the promise rather than the result so that two callers asking for the
   * same position at once share one search instead of racing two. Entries leave
   * as soon as their search settles — *remembering* a completed search is the
   * `CacheStore`'s job, and it outlives this page.
   */
  private inFlight = new Map<string, Promise<Candidate[]>>();
  private store: CacheStore;
  /** Searches served from storage, and searches actually run. */
  hits = 0;
  misses = 0;

  constructor(options: { size?: number; threadsEach?: number; store?: CacheStore } = {}) {
    const plan = defaultPoolPlan();
    const count = Math.max(1, options.size ?? plan.engines);
    const threads = options.threadsEach ?? plan.threadsEach;
    this.engines = [];
    try {
      for (let i = 0; i < count; i++) this.engines.push(new Engine(threads));
    } catch (cause) {
      this.dispose();
      throw cause;
    }
    this.leases = new PriorityLeasePool(this.engines);
    // Defaults to a process-lifetime store, which is exactly the behaviour this
    // class had before persistence. A persistent store is injected by the
    // caller (see `useReview`).
    this.store = options.store ?? new MemoryCacheStore();
  }

  /** Threads per engine actually in use (1 unless the page is cross-origin isolated). */
  get threadsEach(): number {
    return this.engines[0]?.threads ?? 1;
  }

  /** How many engines this pool is running. */
  get size(): number {
    return this.engines.length;
  }

  /**
   * Searches currently in flight. Exposed for tests and diagnostics.
   *
   * Note this is *not* "positions remembered", which is what the old `cached`
   * getter meant: entries now leave this map as soon as their search settles,
   * because remembering moved to the `CacheStore`. Asking the store how much it
   * holds would be an async round-trip to IndexedDB, which no caller needs.
   */
  get inFlightCount(): number {
    return this.inFlight.size;
  }

  /**
   * Analyse one position on whichever engine is free first.
   *
   * Satisfies the same `Analyser` seam as `Engine`, so callers cannot tell the
   * difference apart from throughput.
   *
   * Two layers, doing different jobs. `inFlight` collapses concurrent callers
   * asking for the same position so they share one search rather than racing
   * two — it holds promises, and cannot be replaced by the store, whose entries
   * only exist once a search has finished. The store then persists the result
   * beyond this page load.
   *
   * Sound only because `Engine.analyse` sends `ucinewgame`: a result that
   * depended on the searching engine's history would not be safe to hand to a
   * later caller, let alone a later session.
   */
  analyse(
    fen: string,
    multipv: number = MULTI_PV,
    priority: SearchPriority = "background",
  ): Promise<Candidate[]> {
    // Keyed by width as well as position: a multipv-1 result cannot satisfy a
    // caller that needs the full candidate list, though the reverse would be
    // safe. Keeping them separate is the simpler correctness story, and the
    // narrow entries are the cheap ones anyway.
    const key = cacheKey(fen, multipv, this.threadsEach);
    const pending = this.inFlight.get(key);
    if (pending) return pending;

    // A hit is a call that never reached the search callback, which is where
    // `misses` is counted — so the two can be told apart without threading a
    // flag back out of `readThrough`.
    const missesBefore = this.misses;
    const search = readThrough(this.store, fen, multipv, async () => {
      this.misses += 1;
      const engine = await this.leases.acquire(priority);
      try {
        return await engine.analyse(fen, multipv, priority);
      } finally {
        this.leases.release(engine);
      }
    }, this.threadsEach).then((value) => {
      this.inFlight.delete(key);
      if (this.misses === missesBefore) this.hits += 1;
      return value;
    });

    // A failed search must not be remembered as the answer, or one transient
    // error would poison this position for the rest of the session.
    this.inFlight.set(key, search);
    search.catch(() => this.inFlight.delete(key));
    return search;
  }

  dispose(): void {
    for (const engine of this.engines) engine.dispose();
  }
}
