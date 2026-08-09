# 018 — Curve features v2: scramble clock, mate, rating curvature, and a no-inversion constraint

**Date:** 2026-08-05
**Status:** accepted
**Supersedes:** the *feature list* in [ADR 001](001-winprob-model-family.md) — eight
features become fourteen. The model family is unchanged and ADR 001's reasoning for it
still stands; this is the escalation that ADR closed with, having found "a region the
logistic cannot fit".
**Resolves:** the question left open at `data/schema.py:15` since ingestion was written —
*"whether mate positions belong in the fit at all is still unresolved"*.

## Context

The curve fitted at `27d7994` passed every acceptance criterion and the §7 product gate.
A user then reported a position where it reads badly: White to move, rated 1002, 12
seconds against 59, facing forced mate. The curve returned **0.0705** — the same number it
returns for a ten-pawn deficit, because `Score.scalar` collapses mate to ±10000cp and
`build_features` then clamps that to ±1000cp. Mate and "down a queen and rook" were
literally the same model input.

Investigating that led to a per-region residual analysis of the whole fitting corpus,
which found the mate defect was not the largest one.

## What was measured

Mean residual (predicted − actual) by region, against the v1 curve on
`data/positions.parquet`, 4,000,017 rows:

| Region | n | residual |
|---|---|---|
| Winning +200..1000cp, mover clock 0-10s | 35,270 | **−14.47pp** |
| Mate, mover clock 60-180s | 59,660 | −3.20pp |
| Mate, mover clock 30-60s | 32,372 | −2.60pp |
| Mate against (all) | 141,475 | +4.26pp |
| Mate for (all) | 98,790 | −4.89pp |
| Bullet (base=60s) | 635,690 | −0.53pp |
| Opening (ply<20) | 1,238,571 | −0.50pp |
| Non-mate \|cp\|≥1000 | 52,749 | **+0.22pp** |

Three findings drive this ADR.

**The clock transforms resolve the wrong range.** Clock enters as `exp(-t/60)` and
`tanh(t/120)`:

| clock | `exp(-t/60)` | `tanh(t/120)` |
|---|---|---|
| 3s | 0.951 | 0.025 |
| 10s | 0.846 | 0.083 |
| 60s | 0.368 | 0.462 |
| 120s | 0.135 | 0.762 |

`panic` moves 0.105 across 3→10s, where behaviour changes enormously, and 0.233 across
60→120s, where it barely changes. ADR 001's reasoning for avoiding raw seconds was
correct; the constants were never tuned against outcomes.

**The clamp is fine; only mate was broken.** Non-mate positions past ±1000cp are
calibrated to +0.22pp. ADR 001's claim that ten pawns is behaviourally decisive holds.
What was wrong is that mate shared that clamped channel while scoring differently —
0.0907 actual against 0.1332 predicted when mated against.

**Rating is not linear in its effect.** Residual by rating band: −0.51pp (<1000), +0.25pp
(1000-1300), +0.74pp (1300-1600), −0.23pp (1600-1900), −1.15pp (1900-2200), +0.81pp
(2200+). One linear term cannot hold a sign change at both ends.

## Decision

Fourteen features. The original eight keep their positions, so a refit diff stays
auditable and `coefficients.ts` can be compared index by index:

```
 8  eval:scramble     ev * tanh(stm_clock/15)
 9  scramble_level    exp(-stm_clock/15) - exp(-opp_clock/15)
10  mate              mate_sign
11  mate:panic        mate_sign * exp(-stm_clock/60)
12  mate:scramble     mate_sign * exp(-stm_clock/15)
13  eval:rating2      ev * stm_r^2
```

`mate_sign` is +1 mating, −1 mated against, 0 otherwise, so features 10-12 are identically
zero on the 94% of rows that are not mate. Feature 9 is a difference between players,
preserving ADR 001's symmetry-by-construction guarantee. Features 8 and 13 multiply `ev`
and so vanish at `ev = 0`, needing no opponent counterpart.

**The ±1000cp clamp stays**, validated above.

**Mate is fitted, not hardcoded.** A terminal 0/1 branch was the obvious fix and is wrong:
mated-against scores **0.0907** empirically, because club players do fail to find forced
mates. Hardcoding zero would trade a +4.26pp error for a −9pp one.

**The fit is constrained against inversion** (`fit.py:fit_monotone`). See below.

## The constraint, and why it is narrow

The unconstrained 14-feature fit passed criteria 1-7 and **failed monotonicity**,
predicting **69.6%** when down ten pawns at rating 800 with 1s. Four candidate fixes were
tried and rejected on measurement:

| attempt | result |
|---|---|
| drop `scramble_level` (suspected collinearity) | 3 → **4** failures |
| ridge sweep, `l2` 1e-6 → 1.0 | no effect; 4M rows swamp any penalty |
| `RATING_SCALE` 1000 → 4000 | exact no-op, as it must be for a linear model |
| clip `stm_r` to ±0.3…±0.6 | 3 → 4 failures |

The cause is not a bug. At ≤1000 rated with <10s the empirical curve is nearly flat —
**0.234** down ten pawns against **0.375** up ten pawns, n≈5,900 — because the clock, not
the position, decides the game. The τ=15s terms gave the model enough resolution to fit
that, and on 0.24% support it overshot into a sign flip.

So the constraint enforces **no inversion**, not smoothness and not a shape. The curve may
be as flat as the data says; it may not run backwards. That is exactly what acceptance
criterion 8 has always asserted about the output — making it a property of the fit rather
than a test we hope passes.

This is legitimate because **the empirical curve is monotonic in 16 of 16 rating × clock
cells**. The one apparent dip (≤1000/<10s, 0.373→0.349) is between bands of 197 and 145
rows, inside noise. The constraint binds the extrapolation, not the finding.

Implemented as a squared hinge on grid slopes, solved with L-BFGS. `MONOTONE_PENALTY =
100.0` and `MONOTONE_MARGIN = 0.01`, both by sweep — the margin matters as much as the
weight, since a hinge at margin ≈ 0 stops pushing while the coarser 100cp acceptance grid
can still dip.

## Alternatives considered

- **Terminal 0/1 branch for mate.** Rejected on evidence: see above.
- **Drop `eval:rating`.** Measured 0 monotonicity failures at log-loss 0.57840 — still
  better than v1. Rejected because it leaves `eval:rating2` as a quadratic without its
  linear term, forcing the rating effect to be symmetric about 1600, which is an
  assumption nobody measured.
- **Clamp predictions post-hoc** instead of constraining the fit. Rejected: it ships a
  model known to invert, plus code to hide the inversion.
- **Stochastic optimiser (Adam).** Reached 0 failures at 0.57502 but is not reproducible —
  coefficients moved ~0.024 between seeds. `coefficients.ts` and `goldens.json` are
  committed source and must be exactly regenerable.
- **Backlog item 3 (ply, time control, increment).** Measured at ≤0.53pp per bucket
  against a 3pp bar. Closed as a negative result.
- **Backlog item 4 (material, queen presence).** Measured worthless on the 1,487 searched
  positions in `data/gate_narrowness.jsonl`: predicting `threw`, queen-presence scores
  **0.2357** log-loss against an intercept-only **0.2357** — literally zero information —
  and material adds **0.0005** on top of `log(k)`. Both are already inside `eval_cp`, and
  `positions.parquet` carries no board.

## Consequences

**Held-out (by game), 799,186 positions from 12,431 games:**

| Criterion | Bar | v1 | v2 |
|---|---|---|---|
| `winning_scramble` residual | ≤5pp | −14.47pp | **+3.81pp** |
| `mate_against` residual | ≤2pp | +4.26pp | **−0.52pp** |
| `mate_for` residual | ≤2pp | −4.89pp | **−0.87pp** |
| `unsaturated` residual | ≤0.5pp | −0.03pp | **+0.04pp** |
| `saturated_non_mate` residual | ≤1pp | +0.22pp | **−0.12pp** |
| Held-out log-loss | ≤0.5791 | 0.57912 | **0.57500** |
| Decile calibration | ≤3pp | 1.47pp | **1.37pp** |
| Monotonic in eval | required | pass | **pass** |

The constraint costs **0.00013** log-loss against the unconstrained fit.

**§7 product gate, re-run 2026-08-05 on Lichess 2025-06** — 4,000,032 positions from a
month used nowhere in fitting. All three criteria pass, and criterion 1 improved
off-corpus, which is what confirms the gains are not in-sample artefacts:

| Criterion | Bar | v1 | v2 |
|---|---|---|---|
| 1. Calibration holds off-corpus | ≤3pp | 2.06pp | **1.86pp** |
| 2. Correctness where we differ | fitted wins | 0.5916 vs 1.2754 | **0.5819 vs 1.2331** |
| 3. Narrowness gradient | ≥5× | 11.62× | **11.62×** |

Criterion 2's disagreement region is 19.7% of positions (789,127). Criterion 3 resumed
from the existing 1,487-position checkpoint, so it measures the same searches as the v1
run — the gradient is a property of the narrowness thresholds, which this ADR does not
touch, not of the curve.

The accuracy claims may continue to be made publicly.

The reported position now reads **0.0377** facing mate against **0.0838** for a ten-pawn
deficit. v1 gave 0.0705 for both.

**Makes easy:** a curve that distinguishes mate from a large material deficit; honest
readings in the scrambles the product is about; a monotonicity guarantee that holds by
construction rather than by luck of the fit.

**Watch for:**

- **Correction, 2026-08-08 — the apparent 20pp level error was an unmatched
  comparison.** The 0.445→0.588 curve fixed both ratings and clocks at 800/5s,
  while the 0.234→0.375 empirical rows mixed opponent ratings and clocks. Direct
  held-out comparison on the non-mate corner is 0.343 predicted against 0.326
  actual (+1.69pp); when both players are ≤1000 and under 10s the full-corpus gap
  is +1.41pp. A symmetry-preserving rating×clock level term was identifiable
  (*z* = −24.66) but worsened held-out corner calibration from +0.50pp to +2.66pp
  while improving global log-loss by only 0.000079. No correction is scheduled.
- **Three clock terms now correlate.** ADR 001 already warned that `panic` and
  `clock_level` correlate at ~0.985 and are not individually identified. Adding a second
  clock scale makes this worse, and the fitted signs are not individually interpretable —
  `panic` is +5.81 in v2 against −5.88 in v1, with predictions improving throughout. Judge
  the clock effect from plotted curves, never from coefficients.
- **The fitter is no longer plain Newton-IRLS.** It starts there, then runs L-BFGS on a
  penalised objective. Still deterministic and still convex-ish in practice, but ADR 001's
  "no initialisation or convergence risk" property is weakened. `fit()` is unchanged and
  still used for the unconstrained start.
- **`divergence.ts` hardcoded feature indices** and silently excluded the new clock terms
  from its driver totals. Now derived from `FEATURE_NAMES`, with a test that fails if a
  future refit adds a feature nothing classifies. Any other positional consumer of
  `COEFFICIENTS` would have the same bug.
- **The naming threshold moved.** `rating_diff` went from −0.3455 to −0.3020, so the gap
  needed for `divergenceReason` to name a rating difference rose from 232 to 265 points.
  Product-visible, and not tuned back.

## The methodological finding

Aggregate calibration cannot see this class of defect. The §7 gate's 2.06pp figure is a
maximum over deciles of the *predicted* distribution — and mate rows predict ~0.13, landing
in a decile dominated by the far more numerous, well-calibrated non-mate rows near
−1000cp. A 4pp error on 6% of the corpus averages away; a 14.5pp error on 0.9% of it
survived a passing gate entirely.

`scripts/regional_calibration.py` now reports a fixed set of regions, and
`scripts/fit_winprob.py` prints it as an acceptance criterion. Any future refit is judged
on subpopulations, not only on the aggregate.
