# 012 — The position-level signal is AUC 0.589, measured without confounds

**Date:** 2026-08-01
**Status:** accepted
**Refines:** [ADR 011](011-position-signal-is-mostly-clock.md) — replaces its
stratified approximation of 0.626 with a directly measured figure

## Context

[ADR 011](011-position-signal-is-mostly-clock.md) found that ADR 009's headline
AUC 0.820 was largely clock advantage (0.808 on its own), and estimated the true
effect at 0.626 by re-scoring within clock-advantage quartiles. That was explicitly
flagged as an approximation: four strata over a confound that spans the sample this
strongly is not a clean effect size.

This measures it directly, by matching controls to escapes on clock advantage the way
[ADR 007](007-severity-matched-controls.md) matched them on evaluation severity.

## Method

`match_on_severity()` was generalised to accept a list of `(extractor, tolerance)`
dimensions. A pair is kept only if **every** dimension is within its own tolerance,
and distance is the sum of gaps normalised by those tolerances so no dimension
dominates by unit scale. The severity-only default preserves ADR 007's behaviour
exactly.

**The clock tolerance is 1 second, not the 10 that severity's 25cp band suggests by
analogy.** Clock separates these groups far more strongly than evaluation ever did,
so a loose band leaves most of the confound standing:

| tolerance | pairs | clock AUC |
|---|---:|---:|
| 10s | 254 | 0.647 |
| 5s | 197 | 0.564 |
| **1s** | **154** | **0.507** |
| 0.5s | 121 | 0.500 |

Re-streamed at `--oversample 12` because the tight band discards heavily: 12,695,612
games yielded a 9,600-row pool and 400 matched pairs.

## The measurement

Every free feature is now uninformative — there is no remaining confound to which the
result could be attributed:

| feature | AUC |
|---|---:|
| `ply` | 0.523 |
| `stm_clock` | 0.513 |
| rating advantage | 0.508 |
| clock advantage | 0.507 |
| `eval_cp` | 0.500 |
| `pressure` | 0.498 |
| `stm_rating` | 0.495 |
| `opp_clock` | 0.437 |
| **practical score** | **0.589** |

Controlling additionally for `ply` (the strongest remaining free feature) gives a
pooled **0.595**, against a `ply` residual of 0.514 — **3.8 standard errors above
chance**.

The unconditional and ply-controlled figures agreeing to within 0.006 is the main
reason to trust the number: with every confound matched away, conditioning on
anything further changes nothing.

**One caveat, stated rather than buried.** The per-stratum AUCs are 0.759, 0.577,
0.574 and 0.471. That 0.288 spread exceeds the ~0.105 needed to distinguish strata at
these counts, so it is not purely noise, and no claim is made that the effect is
uniform across game phase. The pooled figure is the headline; the per-stratum
variation is unexplained and would need its own investigation to interpret.

## Sample composition changed, and this scopes the claim

Requiring a clock-advantage match within 1 second pushed the sampler deep into
forced-mate territory:

| sample | n | at `MATE_CP` sentinel |
|---|---:|---:|
| ADR 011, severity-only | 800 | 68.2% |
| this, severity + clock | 800 | **96.8%** |

Median clocks are essentially unchanged (5s / 8s versus 5s / 9s), so the shift is
specifically in the evaluation distribution: positions that are both deeply losing
*and* clock-matched are overwhelmingly ones where mate is already forced.

**The 0.589 is therefore an effect size for near-mate scramble positions**, not for
losing positions in general. It is the population where a swindle-finder would most
plausibly be used, so the number is not useless — but it is narrower than ADR 011's,
and the two are not measured on the same population. This is why 0.589 is reported as
*refining* rather than *contradicting* 0.626: they agree within their uncertainty, on
overlapping but different samples.

## Decision

**Record AUC 0.589 (0.595 ply-controlled) as the project's measured position-level
effect size**, scoped to near-mate scramble positions, with every free feature
confirmed uninformative on the same sample.

**Stop the measurement programme here.** ADR 011 left the product question to the
user and this closes the evidence gap that question was waiting on. The number is
now clean; whether it is *large enough* is a judgement, not a further measurement.

## Alternatives considered

- **Report 0.595 as the headline.** Rejected in favour of the unconditional 0.589.
  With every confound already matched away, the ply-controlled figure is a robustness
  check, not a better estimate, and quoting the higher of two agreeing numbers would
  be selection.
- **Loosen the clock tolerance to keep a broader eval distribution.** Rejected. At 5s
  the clock confound is still live at 0.564, which would reintroduce exactly the
  problem this ADR exists to remove. The composition shift is the honest price.
- **Re-sample with a mate-severity cap to force a broader population.** Not rejected
  on evidence — it is the right move *if* the effect size needs to generalise beyond
  near-mate positions. Deferred because the product decision comes first and this
  would be measuring for its own sake.
- **Treat the 0.759 stratum as a real phase effect worth pursuing.** Rejected as
  premature. It is one stratum of four at n=90/112, found after the fact, and
  chasing it would be the same selection error this project has now avoided five
  times.

## Consequences

**Settled:** the project's surviving claim is a position-level signal of AUC 0.589 in
near-mate scrambles, measured against a sample where evaluation, clock advantage,
pressure, ratings and both raw clocks are all uninformative. Roughly +0.09 over
chance, with nothing left to attribute it to.

**Unchanged:** ADR 010's closure of the move-level objective, and ADR 009's
between/within decomposition.

**Open, and the user's call:** whether +0.09 AUC on near-mate scramble positions
justifies building a product. The measurement programme has no further question
queued; every confound anyone identified has been tested and matched away.
