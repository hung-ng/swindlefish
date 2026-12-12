# 025 — Curves are fitted on the Stockfish 16 eval scale

**Date:** 2026-12-12
**Status:** accepted
**Follows:** [ADR 022](022-eval-alignment-defect.md), whose aligned extractor produced the
rows measured here.

## Context

Curve v3.1 was fitted on twelve Lichess months, 2025-11 to 2026-10, and passed every
gate on fresh games from those months. On 2026-11, a month used for nothing else, it
failed the 3pp calibration bar: 6.15pp worst decile, overconfident on winning
positions. The aligned baseline failed the same way (6.09pp).

Scored month by month, the curve was calibrated within 1.9 to 2.4pp from 2025-11 to
2026-07, then 2.75pp in August, 4.87pp in September, 5.70pp in October and 6.15pp in
November. The twelve-month fit had averaged across a change.

## What was measured

**The change is in Lichess's evals, not in its players.** At +400 to +1000cp the
expected score fell 4 to 5pp from July to October within every rating band and every
speed, while more positions were reported in that range, earlier in the game. The
share of games carrying evals stayed at about 10%.

**Same positions, three engines.** 4,500 positions (1,500 each from 2026-05, 2026-07
and 2026-11) were evaluated at depth 12 and compared with the Lichess eval of the same
position:

| Month | Lichess on Stockfish 16 (app settings) | Lichess on Stockfish 19 |
|---|---|---|
| 2026-05 | 1.013 | 0.787 |
| 2026-07 | 1.037 | 0.800 |
| 2026-11 | 1.298 | 1.014 |

Slopes are least squares through the origin, both evals within ±1000cp. Before
August, Lichess evals sit on Stockfish 16's scale; by November they sit on Stockfish
19's, about 1.25 times larger. The factor is not constant: about 1.4 from 300 to
600cp and below 1 under 100cp.

**Cause.** fishnet v2.14.0 (2026-07-24) moved Lichess's analysis clients to a
Stockfish dev build with the SFNNv16 network, and v2.14.1 (2026-09-05) to Stockfish
19, which also refits the constants that convert internal score to centipawns.
Clients update over weeks, which matches the ramp.

Stockfish 16 here is a native build of the `sf_16` tag with the network the app ships
(`nn-5af11540bbfe.nnue`), standing in for the app's WASM build, which ignores UCI input
under Node. Same search and network at fixed depth on one thread; not compared with the
WASM build directly.

## Decision

Win-probability curves are fitted on evals on the app's Stockfish 16 scale. For
Lichess data that means games played before August 2026. Off-corpus checks on later
months re-score each sampled position with Stockfish 16 at the app's settings (depth
12, MultiPV 20, best line) and keep the Lichess eval only for reference.

The app scores every position with its own Stockfish 16 search and falls back to the
PGN `%eval` only for a state not yet searched (`assembleReview` in
`app/src/review/pipeline.ts`). Finished reviews are therefore on the curve's scale for
both Lichess and chess.com games. Inflated Lichess evals reach the curve only in the
seeded bar before the search catches up.

## Alternatives considered

- **Fit on Lichess's new scale.** Rejected. It matches neither of the app's eval
  sources once the search finishes, and Lichess can change engines again.
- **Rescale new Lichess evals by one factor.** Rejected for fitting. The factor varies
  with eval size, and a fixed multiplier would bake in one month's estimate.
- **Fit across the change.** This is what v3.1 did, and it failed off-corpus.

## Consequences

- Plan 001's v3.2 and v3.3 rounds fit on 2025-11 to 2026-07 only. v3.3's candidate
  passed G1 to G5 on unread windows of those months; G8 and G9 run on December 2026
  re-scored with Stockfish 16 (`research/scripts/rescore_sf16.py`).
- Each new Lichess month used for fitting must first be shown to share the Stockfish
  16 scale, or be re-scored.
- If the app moves to a newer engine, its eval scale moves too, and the curve must be
  refitted or checked against it.
- Whether to rescale or drop the PGN `%eval` seed for Lichess games is left to the ship
  step.
