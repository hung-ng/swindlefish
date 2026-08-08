# 001 — Win-probability model family

**Date:** 2026-07-31
**Status:** accepted

## Context

Plan 001 Phase 3 needed a functional form for
`WP(eval, stm_rating, opp_rating, stm_clock, opp_clock, ply, time_control)`.

The plan proposed starting with a **logistic in eval whose slope varies with rating
and clock**, escalating to interaction terms and then gradient-boosted trees only if
that underfits.

Phase 2 then measured something the plan had not anticipated. Low clock does not
merely flatten the curve — it is **asymmetric**. At `<1200`, `+8` pawns with under
10s scored ~0.36 against ~0.93 with over 2m, while the losing side barely moved.
Being winning and short of time is far worse than being losing and short of time is
good.

A pure slope model is symmetric about `eval = 0` by construction. It cannot
represent that finding at all.

## Decision

Logistic, linear in parameters, with **both** a slope and a level component:

    score = sigma( slope(rating, clock) * eval  +  level(clock, ratings) )

Eight features: five multiplying `eval` (the slope effect) and three entering
additively (the level effect). Clock enters as `tanh(clock/120)` for the slope and
`exp(-clock/60)` for the level; rating is centred at 1600 and scaled by 1000; eval
is clamped to ±1000cp before scaling.

The asymmetry terms are **differences** between the two players (`panic - opp_panic`,
`stm_c - opp_c`, `rating_diff`), so a symmetric position is exactly 0.5 by
construction rather than by luck of the fit.

Fitted by hand-written Newton-IRLS rather than scikit-learn, because the target is a
*continuous* expected score in `{0, 0.5, 1}` — draws are genuinely half a point.
`LogisticRegression` requires integer labels and would force draws to be dropped or
duplicated, distorting precisely the region Phase 2 showed matters most.

## Alternatives considered

- **Pure slope model, as the plan proposed.** Rejected on evidence: it cannot express
  the asymmetry Phase 2 measured. Adopting it would have baked a known-wrong
  assumption into the project's central asset.
- **Gradient-boosted trees.** Not attempted. The linear form already meets every
  acceptance criterion with room to spare (1.47pp calibration against a 3pp
  tolerance), so the accuracy case is unproven, and it would cost the monotonicity
  guarantee and the plottable, reasoned-about curve the plan explicitly prefers.
  Worth revisiting only if a later phase finds a region the logistic cannot fit.
- **scikit-learn `LogisticRegression`.** Rejected: cannot represent draws as 0.5.

## Consequences

**Verified on 4,000,017 positions from 62,155 games, held out by game:**

| Criterion | Result |
|---|---|
| Calibration (±3pp across deciles) | **1.47pp** max gap — pass |
| Beats Lichess formula on log-loss | 0.57912 vs 0.73831 — pass |
| Beats Stockfish WDL on log-loss | 0.57912 vs 0.80108 — pass |
| Monotonic in eval, 6×6 rating/clock grid | pass |
| Sane at sparse extremes | pass |

In the Phase 2 gate region (`eval ≤ -4`, rating `<1600`, held out) the fitted curve
predicts **21.09%** against an observed **22.14%**, where Lichess says 7.89% and
Stockfish says 3.93%. Log-loss there is 2.4× better than Lichess and 3.0× better
than Stockfish. This is the project's core claim, now measured on held-out data.

**Makes easy:** plotting and reasoning about the curve; a convex fit with no
initialisation or convergence risk; refitting as a data change, since coefficients
live in a versioned JSON artifact rather than in code.

**Watch for:**

- `panic` and `clock_level` correlate at ~0.985 and are **not individually
  identified** — on synthetic data with known truth they can each be off by ~0.13
  while predictions stay exact to five decimals. Only their sum is meaningful. Judge
  the clock effect from plotted curves, never from either coefficient alone.
- The `panic` coefficient is large (−5.88) relative to `eval` (0.13). This is real,
  not a bug: it fires only on clock *asymmetry*. With both clocks equal the model
  returns 0.517 whether that is 1s or 300s, which is correct — being mutually short
  of time is not a disadvantage.
- `ply` and `time_control` are accepted by the protocol but unused by this fit. Base
  time and increment are in the dataset if a later phase wants them.
- Material is fixed at the opening value in the `StockfishWDL` baseline, since the
  fitting rows carry no board. Slightly biases that baseline in endgames.
