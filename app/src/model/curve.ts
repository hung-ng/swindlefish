/**
 * Which win-probability curve the app scores with.
 *
 * v2 is the published curve. v3.4 (Plan 001, ADR 025) passed its gates on unread
 * windows of the fitting months and waits for the December 2026 off-corpus check;
 * it stays off until that passes. `VITE_SWINDLEFISH_CURVE=v3.4` turns it on for a
 * local build so it can be looked at before then.
 */
export type CurveVersion = "v2" | "v3.4";

export const DEFAULT_CURVE: CurveVersion = "v2";

export function curveFromEnv(value: string | undefined): CurveVersion {
  return value === "v3.4" ? "v3.4" : DEFAULT_CURVE;
}

export const ACTIVE_CURVE: CurveVersion = curveFromEnv(
  import.meta.env.VITE_SWINDLEFISH_CURVE,
);
