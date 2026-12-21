/**
 * Set VITE_SWINDLEFISH_CURVE=v6.1 for the experimental classical refit.
 * Set VITE_SWINDLEFISH_CURVE=v6 for the broader fit and pre-move risk estimates.
 *
 * v2 is the published curve. v3.4 (Plan 001, ADR 025) passed its gates on unread
 * windows of the fitting months and waits for the December 2026 off-corpus check;
 * it stays off until that passes. `VITE_SWINDLEFISH_CURVE=v3.4` turns it on for a
 * local build so it can be looked at before then.
 *
 * v4 (ADR 026) is a tree model over the game's history: pace, eval swings and
 * material on top of v3.4's inputs. It needs a position's history, so positions
 * without one (the first ply, hypothetical lines) are scored with v3.4.
 */
export type CurveVersion = "v2" | "v3.4" | "v4" | "v5" | "v6" | "v6.1";

export const DEFAULT_CURVE: CurveVersion = "v2";

export function curveFromEnv(value: string | undefined): CurveVersion {
  return value === "v3.4" || value === "v4" || value === "v5" || value === "v6" || value === "v6.1"
    ? value
    : DEFAULT_CURVE;
}

export const ACTIVE_CURVE: CurveVersion = curveFromEnv(import.meta.env.VITE_SWINDLEFISH_CURVE);
