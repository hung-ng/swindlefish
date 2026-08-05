/**
 * The fitted human win-probability curve, as published.
 *
 * Copied from `data/winprob_fit.json` — which is gitignored, because `/data/`
 * holds regenerable multi-gigabyte artifacts. This app is static and must build
 * from a fresh clone, so the fifteen numbers that constitute the model live here
 * as source rather than as a build-time asset.
 *
 * Provenance: fit over 4,000,017 Lichess positions, split by game
 * (3,200,831 train / 799,186 test; 49,724 / 12,431 games), test log-loss
 * 0.57500. Beats the Lichess formula (0.738) and Stockfish WDL (0.801).
 * See ADR 018 for the v2 feature set — which adds a scramble-scale clock pair, a
 * signed mate indicator, and rating curvature to ADR 001's original eight — and
 * `winprob/fit.py` for the feature spec.
 *
 * Fitted under a no-inversion constraint (`fit.py:fit_monotone`): the curve may be
 * as flat as the data says, but may never report a lost position as better than a
 * won one. Unconstrained, the v2 design predicted 69.6% when down ten pawns at
 * rating 800 with 1s.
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
  "eval:scramble",
  "scramble_level",
  "mate",
  "mate:panic",
  "mate:scramble",
  "eval:rating2",
] as const;

export const COEFFICIENTS: readonly number[] = [
  0.10026191589542371, 0.0941446456011477, 0.12744370714979636, 0.10534393425927925,
  -0.051924945516898934, 5.806993049248146, 5.48924694794469, -0.301964435441775,
  0.02478276259061929, -4.728882007765927, 0.47716627287602226, 1.5718210395894483,
  -2.040021889063312, 0.02237470450626424,
];

export const INTERCEPT = 0.06748412475602636;
