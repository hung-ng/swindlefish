# 019 — Maia policy entropy carries no outcome signal; narrowness is not time trouble

**Date:** 2026-08-08
**Status:** accepted
**Closes:** the proposal that Maia policy entropy could serve as a cheap difficulty
feature in place of narrowness.
**Resolves:** the re-measurement [ADR 018](018-curve-features-v2.md) left owed — whether
the v2 scramble terms had absorbed what v1 saw as narrowness signal.
**Subsequent:** [ADR 020](020-fitted-narrowness-adds-no-outcome-accuracy.md) fits `k`
directly and closes it after a pre-registered 100,004-position pilot finds no measurable
game-outcome accuracy.

## Context

The improvement backlog put Maia policy entropy ahead of narrowness (`k`) on a cost
argument, not an evidential one. Both are meant to measure the same thing — how hard a
position is to hold — but `k` costs a depth-12 multipv-20 search per row and entropy costs
a single Maia policy evaluation. That search cost is the *entire* reason fitting `k` breaks
instant Lichess grading, so if entropy carried most of `k`'s signal the expensive item
could be skipped outright.

The measurement that would decide it was named at the time: the overlap between `log(k)`
and Maia entropy on the already-searched positions in `data/gate_narrowness.jsonl`. It was
never run. Entropy was ranked first on an untested premise.

ADR 018 separately flagged that the `k` gradient was owed a re-run. The v2 curve fits
short-clock behaviour far better than v1, so some of what looked like narrowness may have
been time trouble the old curve could not express.

Both were measured together, on the same 1,487 positions, because they are the same
question asked from two sides: *is there anything in `k` that something cheaper already
explains?*

## What was measured

`research/scripts/narrowness/narrowness_entropy.py`, on all 1,487 searched positions in
`data/gate_narrowness.jsonl`, joined to `data/gate_moves.parquet` on FEN for the ratings
and clocks the checkpoint does not carry. Maia is rating-conditioned, so each position was
evaluated under the network nearest the mover's own rating.

The logistic reproduces ADR 018's recorded figures for this file exactly — intercept-only
**0.2357**, `log(k)` **0.1942** — which is what licenses comparing the new numbers to the
old. Held-in, matching the protocol those numbers were produced under.

**Entropy and `k` are related but not redundant.** Pearson `log(k)` vs entropy **+0.437**,
Spearman **+0.392**.

**Predicting `threw`:**

| Model | Log-loss |
|---|---|
| intercept only | 0.2357 |
| **maia_entropy only** | **0.2357** — zero information |
| maia_top1 mass only | 0.2357 |
| `log(k)` only | 0.1942 |
| `log(k)` + maia_entropy | 0.1806 |

**The null is genuine, not a fitting artifact.** Entropy coefficient **+0.0096**, standard
error 0.165, **z = 0.06**. Throw rate is flat across entropy quartiles — 6.5%, 6.2%, 7.0%,
5.6% — while entropy spans 0.00 to 3.10 nats.

**The trap this sets.** Entropy tracks `k` cleanly in the bucket table, which reads as
encouraging until it is asked to predict anything:

| k | n | throw rate | mean entropy | mean top-1 mass |
|---|---|---|---|---|
| 1 | 148 | 28.4% | 0.908 | 0.720 |
| 2-3 | 152 | 9.9% | 1.065 | 0.640 |
| 4-11 | 270 | 8.1% | 1.431 | 0.538 |
| 12-20 | 917 | 1.6% | 1.690 | 0.484 |

Entropy rises monotonically with `k` across every bucket. It still has no independent
purchase on outcomes.

**`k` is not time trouble in disguise.** Against the v2 clock transforms
(`exp(-t/15)` scramble and `exp(-t/60)` panic) on the same rows:

| Model | Log-loss |
|---|---|
| intercept | 0.2357 |
| v2 clock terms only | 0.2353 |
| `log(k)` only | 0.1942 |
| v2 clock + `log(k)` | 0.1939 |

`corr(log k, scramble term)` = **0.082**. The gradient survives inside every clock stratum
with adequate support:

| Clock | k≤3 | k≥12 | ratio |
|---|---|---|---|
| <10s | 13.5% (n=52) | 1.7% (n=239) | 8.0× |
| 10-30s | 18.6% (n=102) | 1.5% (n=274) | 12.8× |
| 30-120s | 22.2% (n=135) | 2.0% (n=354) | 11.2× |

## Decision

**Maia policy entropy is rejected as a curve feature.** It cannot substitute for `k`,
because it does not predict `threw` at all. It joins ply/time-control/increment and
material/queen-presence as a measured zero.

**Narrowness inherits first place among candidate features**, and the re-measurement
ADR 018 demanded has now been paid rather than assumed. The signal is not clock, it is not
material (ADR 018: +0.0005 over `log(k)`), and it is not something a free behavioural proxy
reproduces.

**This does not authorise a refit.** Fitting `k` was never blocked on evidence — it is
blocked on a product regression, since a curve that reads `k` cannot grade a position
without a local search, and Lichess reviews are graded today in ~1 ms straight from the
PGN's `%eval`. Nothing here makes that trade cheaper; it only removes the hope that a free
proxy would make it unnecessary.

**What is *not* claimed.** Entropy adds 0.0136 *conditioned on* `log(k)` (0.1942 → 0.1806),
so it is not inert in every context. That effect is second-order and only exists once the
search that produces `k` has already been paid for — which defeats the whole cost argument
entropy was proposed on. It is recorded rather than pursued.

## Alternatives considered

- **Maia top-1 mass instead of entropy.** Measured on the same rows: **0.2357**, identical
  to intercept-only. The simpler statistic fails the same way, so this is not entropy's
  sensitivity to a long tail of near-zero moves.
- **Blame the rating-conditioning.** Each position was scored under the network nearest the
  mover's rating, which is the intended use. A rating-shifted network (ADR 002's clock
  proxy) would change which network scores a position but not the finding that policy shape
  is uncorrelated with throwing — the quartile table is flat, not mis-levelled.
- **Keep the question open pending a larger sample.** Rejected. At z = 0.06 the point
  estimate is indistinguishable from zero, and the effect would have to be an order of
  magnitude larger than measured to survive. Holding it open would be the same failure
  mode ADR 017 refused.
- **Fit entropy jointly and report the 0.0136 gain as a pass.** Rejected. The premise was
  that entropy *replaces* `k`; scoring it *with* `k` answers a different question than the
  one that ranked it first, and reporting the conditional gain as a win would be moving the
  criterion after seeing the data.

## Consequences

**Established:** the throw-rate gradient is a property of narrowness itself, measured
across three independent clock strata after the v2 refit. This is the strongest the `k`
finding has been, and it is now the only large untapped effect the project has located.

**Established:** a feature can correlate cleanly with a known-good predictor and still
carry zero information about the target. Entropy rises monotonically across all four `k`
buckets and predicts nothing. Correlation with a good feature is not evidence; only the
target regression is. This is the third time in this project a promising proxy has
evaporated under a baseline check (ADR 011's 0.820 → 0.589, ADR 016's 4.53× → confounded).

**Makes hard:** there is no longer a cheap route to narrowness. Every remaining path to the
project's largest measured effect requires a depth-12 multipv-20 search per position, with
the product consequences that implies.

**Watch for:** absolute throw levels here are **not publishable**. `gate_moves.parquet`
oversamples scrambles by construction, so only gradients and relative comparisons are
findings — the same constraint ADR 018 records. The >120s stratum (n=74, 11
narrow rows) is excluded from the strata table above as underpowered; it is in the artifact.

**Artifacts:** `research/scripts/narrowness/narrowness_entropy.py`,
`data/narrowness_entropy.json` (correlations, log-losses, bucket table),
`data/narrowness_entropy.parquet` (per-position Maia policies, cached so the measurement
re-runs without lc0).

**No coefficients moved.** The §7 gate pass is untouched; this ADR spends no gate currency.
