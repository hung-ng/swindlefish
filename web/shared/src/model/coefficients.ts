/**
 * The fitted human win-probability curve, as published.
 *
 * Copied from `data/winprob_fit.json` — which is gitignored, because `/data/`
 * holds regenerable multi-gigabyte artifacts. This app is static and must build
 * from a fresh clone, so the nine numbers that constitute the model live here as
 * source rather than as a build-time asset.
 *
 * Provenance: fit over 4,000,017 Lichess positions, split by game
 * (3,200,831 train / 799,186 test; 49,724 / 12,431 games), test log-loss
 * 0.5791. Beats the Lichess formula (0.738) and Stockfish WDL (0.801).
 * See ADR 001 for the model family and `winprob/fit.py` for the feature spec.
 *
 * If the curve is ever refit, regenerate goldens
 * (`scripts/generate_winprob_goldens.py`) and update both together — the test
 * in `winprob.test.ts` asserts they agree, so they cannot drift apart silently.
 */

/** Order matches `fit.py:FEATURE_NAMES`. */
export const FEATURE_NAMES = [
  "eval",
  "eval:clock",
  "eval:rating",
  "eval:opp_clock",
  "eval:rating_diff",
  "panic",
  "clock_level",
  "rating_diff",
] as const;

export const COEFFICIENTS: readonly number[] = [
  0.1311060697614391, 0.10771611920107456, 0.1269884983032429, 0.1019870034074057,
  -0.05229968120960259, -5.879089256602598, -3.0582920644617517, -0.3455133821774862,
];

export const INTERCEPT = 0.06862797909798668;
