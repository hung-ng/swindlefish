/**
 * How long a chess.com review will take, before it starts.
 *
 * Lichess games are not estimated: they arrive with `%eval` on every ply and
 * grade in about a millisecond, so there is nothing to warn about.
 */

/**
 * Seconds for *one* engine to search *one* position at depth 12 / multipv 20.
 *
 * Measured end-to-end, not assumed: a 68-ply chess.com game reviewed in 7.83s on
 * an 8-core machine running 4 engines x 2 threads, which implies ~0.69s per
 * position per engine. Rounded up to 1.0 as a deliberate margin — the sample is
 * one game on one machine, and a review that finishes sooner than promised is
 * the harmless direction to be wrong in.
 *
 * The previous value was 4, taken from the ~4.6s single-threaded WKWebView
 * figure in `stockfish.ts`. That number is real but describes a different
 * engine build, and using it as a per-engine rate for a threaded pool
 * overstated a 34-move review as five minutes when it took eight seconds.
 * Anything measured on the single-threaded build belongs in that comment, not
 * in this constant.
 */
export const SECONDS_PER_POSITION_PER_ENGINE = 1;

/**
 * Speed-up from giving one engine two threads rather than one.
 *
 * Measured in `stockfish.ts`: across 23 positions on an 8-core machine, 4
 * engines x 2 threads took 8.7s where 8 engines x 1 thread took 13.0s. Per
 * engine that is roughly a 1.5x gain, which is what this scales by — a 20-way
 * multipv search parallelises well internally, so threads are not wasted.
 */
const THREAD_SPEEDUP = 1.5;

/**
 * Estimated seconds to analyse `positions` across a pool.
 *
 * Positions in a review are independent, so wall-clock falls roughly linearly
 * with the number of engines. That is what made the old fixed `positions * 4`
 * estimate wrong by more than an order of magnitude: it quoted the
 * single-engine, single-threaded cost regardless of how many cores the machine
 * actually had, so an 8-core laptop was told to expect five minutes for a review
 * that finished in eight seconds.
 */
export function estimateSeconds(
  positions: number,
  plan: { engines: number; threadsEach: number },
): number {
  const engines = Math.max(1, plan.engines);
  const threadGain = plan.threadsEach > 1 ? THREAD_SPEEDUP : 1;
  return (positions * SECONDS_PER_POSITION_PER_ENGINE) / (engines * threadGain);
}

/** Human-readable estimate: seconds under a minute, whole minutes above. */
export function formatEstimate(seconds: number): string {
  if (seconds < 60) return `≈${Math.max(1, Math.round(seconds))} sec`;
  return `≈${Math.round(seconds / 60)} min`;
}
