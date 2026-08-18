/**
 * The first audit run was invalidated after review found that it sampled only an
 * encounter-order prefix and reused engine state between positions. Keep the
 * measured failure visible, but never treat it as release evidence until the
 * corrected audit is rerun.
 */
export const BRILLIANT_ENABLED = false;

export const BRILLIANT_AUDIT = {
  auditValid: false,
  invalidationReason: "Corrected corpus sampling and engine reset require a rerun.",
  corpus: "lichess-2025-07",
  corpusMoves: 50015,
  flagged: 1041,
  validated: 74,
  frequency: 0.02081375587323803,
  precision: 0.74,
  frequencyPassed: true,
  precisionPassed: false,
  precisionStatus: "fail",
  reportSha256: "d8b2b2d109f0f900e566c9de05e4d9fc3b015cacb82272d9ae7ac52cf3052227",
} as const;
