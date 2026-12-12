/**
 * The Plan 001 v3.4 curve (ADR 025), behind the switch in `curve.ts`.
 *
 * Copied from `data/v34_report.json` (gitignored with the rest of `/data/`).
 * Features: `fit.py:FEATURE_NAMES_V3_FLAG_INC_R`, ported in `featuresV34.ts`.
 *
 * Provenance: `fit_monotone` on the dense no-inversion grid, over 5,970,189
 * Lichess positions from 2025-11 to 2026-07 (8 per game, windows at phase 0.5),
 * the months whose evals share the app's Stockfish 16 scale. Gates on 5,969,857
 * unread positions from 746,361 games of the same months (phase 0.375),
 * guaranteed predictions: log-loss 0.57305 against 0.57911 for the
 * aligned v2 refit, worst decile 1.82pp, winning scramble
 * +2.74pp.
 * Still to pass: the December 2026 off-corpus check, re-scored with Stockfish 16.
 *
 * Scored through `guardedLogit`, which floors the eval slope at zero: no score can
 * fall as the eval rises. Regenerate with
 * `generate_winprob_goldens.py --v34 data/v34_report.json` and update both
 * together; `winprobV34.test.ts` asserts they agree.
 */

export const COEFFICIENTS_V34: readonly number[] = [
  -0.03765422186735637, 0.09864421654241196, 0.16190380709843252,
  0.10076589657703022, -0.0795415387755439, -1.6839914940752088,
  0.4255138284742191, 0.4940107825443166, 0.17628335863688738,
  -2.9645006112250547, 0.36787594674773855, 1.6324384682972328,
  -0.5537185703521075, 0.04703779946703482, 0.6702029070925224,
  -0.0015337321253392296, 0.08840185485237838, -1.9576865633258616,
  -0.06471158420688201, -1.9948399882959715, -0.24337368521930014,
];

export const INTERCEPT_V34 = -0.09566779950236412;
