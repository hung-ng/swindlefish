# 007 — Severity-matched controls close ADR 003's sampling caveat

**Date:** 2026-08-01
**Status:** accepted

## Context

[ADR 003](003-practical-scoring-gate.md) recorded that the Plan 002 sampler produced
equal-sized escape and control groups but did not match them by evaluation severity,
so Stockfish's evaluation separated the groups on its own at AUC 0.639 where ≈0.5 was
expected. That made the AUC half of the pre-registered §7 gate unreadable: any metric
correlated with evaluation inherits the separation for free, and practical score
improved on it by only 0.011.

The caveat was flagged, left open through Plan 003, and is the last item blocking an
informative gate re-run now that [ADR 005](005-probability-weighted-trap-metric.md)
supplied a working trap metric and
[ADR 006](006-fitted-temperature-and-calibration.md) paid the fit and calibration
debts.

**The mechanism.** Escapes and controls are both drawn from lost positions, but a
merely bad position gets saved far more often than a catastrophic one. Sampling each
group independently therefore leaves controls systematically more severe:

| sample | escape mean | control mean | eval AUC |
|---|---:|---:|---:|
| primary (n=189/217) | −524 | −823 | 0.639 |
| secondary (n=400/400) | −2188 | −2678 | 0.541 |

## Coarse strata were tried first and were insufficient

The obvious implementation — bucket positions into severity bands and truncate each
band to equal counts — was implemented and measured before being rejected. Bucketing
at −600 / −1000 / −2000 moved primary eval AUC only from 0.639 to **0.591**.

Diagnosing the residual showed why: 175 of the 189 pairs landed in a single band
(−400 to −600cp), and *within* that band escapes still sat systematically milder than
controls (−460 versus −479, AUC 0.605 inside the bucket alone). A 200cp-wide bucket
is simply too coarse to remove a ~20cp systematic gap. Widening the strata makes this
worse; narrowing them far enough to help is nearest-neighbour matching by another
name.

This is recorded rather than silently replaced because "we matched on severity" is a
claim that sounds equally true of both implementations, and only one of them works.

## Decision

**Pair each escape with the nearest unused control by `eval_cp`, one-to-one, with a
25cp tolerance.** Escapes are processed most-severe first, so the scarce deep-losing
positions claim their partners before the plentiful mild ones compete for them; pairs
whose evaluations differ by more than `SEVERITY_TOLERANCE_CP` are rejected rather
than accepted at a distance.

Measured two ways. First, retrofitted onto the *existing* Plan 002 samples, which
isolates the matching from any resampling effect:

| sample | eval AUC before | eval AUC after | n before | n after |
|---|---:|---:|---:|---:|
| primary | 0.639 | **0.480** | 189/217 | 162/162 |
| secondary | 0.541 | **0.488** | 400/400 | 368/368 |

Then on freshly streamed samples at full size, which is what the gate will actually
consume — 400 matched pairs drawn from a 3,200-row pool over 570,418 games:

| sample | n | escape mean | control mean | eval AUC |
|---|---:|---:|---:|---:|
| primary | 400/400 | −1063 | −1063 | **0.497** |

The evaluation distributions are identical to the centipawn, and AUC sits at 0.497
against the ≈0.5 the gate assumes. This is what an uninformative evaluation looks
like.

The freshly streamed secondary sample matches equally well (means −7145 versus
−7143, AUC 0.498, from 4,128,887 games) — but **its AUC should not be read as
evidence that matching works**, because the scramble regime is saturated: 68.2% of
its positions sit at the `MATE_CP` sentinel of −10000, so 46.6% of all escape/control
pairs are tied on evaluation by construction rather than by matching. The primary
regime, which carries the pass/fail, has no such saturation and is where the 0.497
above is meaningful.

**`--limit` now counts matched pairs, not raw rows**, and the sampler over-collects
by `--oversample` (default 4×) to leave matching a pool to draw from. `--no-match`
reproduces the old behaviour for comparison.

## Alternatives considered

- **Equal-count severity strata.** Implemented, measured at AUC 0.591, rejected —
  see above. Kept in this record because the failure is instructive.
- **Reweighting instead of discarding.** Rejected for now. Inverse-propensity weights
  would retain every row, but they change what the reported AUC *means* and would
  need their own validation; discarding ~14% of rows is the cheaper, more legible
  fix, and the sample is not compute-bound at this size.
- **Matching on more covariates (clock, rating, ply).** Rejected as premature. Only
  evaluation was measured to leak. Matching on covariates that do not leak costs
  sample size for nothing, and the regime slicing already constrains clock.
- **Widening the tolerance to retain more pairs.** Rejected. 25cp already yields 162
  primary pairs, and the tolerance is the only thing preventing the residual gap that
  sank the stratified version.

## Consequences

**Closed:** ADR 003's open sampling caveat. For the first time the AUC half of the §7
gate is readable — a practical-score AUC above 0.5 would now mean something the
evaluation is not already supplying.

**Cost:** roughly 14% of rows are discarded as unpairable (189 → 162 primary,
400 → 368 secondary), and streaming must over-collect to compensate. The discarded
rows are exactly the ones whose severity rather than whose move quality would have
made the groups separable.

**Not affected:** the top-3 uplift half of the gate, which never depended on control
matching. ADR 003's +4.8pp failure on that criterion stands unchanged.

**Now unblocked:** every debt named by ADR 003 and Plan 003 is paid — widened reply
support (ADR 004), probability-weighted trap metrics (ADR 005), fitted `T` and
measured calibration (ADR 006), and severity-matched controls here. The §7 gate can
be re-run at its unchanged thresholds, reporting `trap_ev` and `trap_mass` alongside
`delta`, and the result will be informative either way.

**Carried in as a known defect:** high-confidence reply predictions remain
overconfident by ~17pp (ADR 006).
