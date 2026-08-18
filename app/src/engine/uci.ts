/**
 * Fixed by the evidence, not by taste. Plan 013 §3b measured the narrowness
 * gradient at exactly depth 12 / multipv 20, so the k thresholds the product
 * displays are only meaningful at these settings.
 */
export const SEARCH_DEPTH = 12;
export const MULTI_PV = 20;

/** Matches the magnitude the fitting pipeline used for mate. */
export const MATE_CP = 10000;

export interface ParsedInfo {
  multipv: number;
  depth: number;
  evalCp: number;
  /**
   * Whether the score was a forced mate rather than a centipawn evaluation.
   *
   * `evalCp` collapses mate to +/-MATE_CP, which clamps to the same model input as
   * a ten-pawn deficit — but the two score differently (ADR 018), so the curve
   * needs the distinction preserved alongside the scalar.
   */
  isMate: boolean;
  /** First move of the principal variation. */
  uci: string;
  /** Complete principal variation, beginning with `uci`. */
  pv: string[];
}

/**
 * Parse one UCI `info` line into a candidate, or null if it carries no move.
 *
 * Engines emit many info lines per search — currmove updates, bounds, string
 * messages. Only lines with both a score and a pv describe a candidate.
 */
export function parseInfoLine(line: string): ParsedInfo | null {
  if (!line.startsWith("info ")) return null;

  // `\bpv\s` would also match "multipv", so the token is anchored on whitespace.
  const pvMatch = /(?:^|\s)pv\s+(.+)$/.exec(line);
  if (!pvMatch) return null;
  const pv = pvMatch[1].trim().split(/\s+/);
  if (pv.length === 0 || pv[0] === "") return null;

  const depthMatch = /\bdepth\s+(\d+)/.exec(line);
  const multipvMatch = /\bmultipv\s+(\d+)/.exec(line);
  const cpMatch = /\bscore\s+cp\s+(-?\d+)/.exec(line);
  const mateMatch = /\bscore\s+mate\s+(-?\d+)/.exec(line);

  if (!cpMatch && !mateMatch) return null;

  const evalCp = cpMatch
    ? Number(cpMatch[1])
    : Number(mateMatch![1]) >= 0
      ? MATE_CP
      : -MATE_CP;

  return {
    multipv: multipvMatch ? Number(multipvMatch[1]) : 1,
    depth: depthMatch ? Number(depthMatch[1]) : 0,
    evalCp,
    isMate: mateMatch !== null,
    uci: pv[0],
    pv,
  };
}
