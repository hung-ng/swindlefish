# 015 — Maia gives the bait real mass, but only in a fifth of positions

**Date:** 2026-08-03
**Status:** accepted
**Scopes:** [ADR 014](014-opponent-support-excludes-the-tempting-move.md) — support
starvation is a `StockfishNoise` property, not a property of opponent models in general
**Does not close:** the move-level objective. It has still never been fairly tested.
**Records a design error:** Plan 010's Phase 1 criterion was constructed on a
distributional assumption that the measurement falsified.

## Context

[ADR 014](014-opponent-support-excludes-the-tempting-move.md) established that depth-2
expectimax is implemented and correct, and that the binding constraint is the opponent
model: `StockfishNoise` assigned the trap-springing reply a median weight of exactly
0.0000, absent from its support in 91/120 positions, at any temperature.
Plan 010 was pre-registered to test the two
opponent models whose support can contain a tempting-but-bad move.

Between ADR 014 and Plan 010, a measurement landed that neither had: `human_bait_rate.py`
scanned 18,000 human moves and found club players take tempting-but-losing captures
**206/5,556 = 3.7%** of the time overall, and **48/2,080 = 2.3% [1.7%, 3.1%]** in the
severe stratum (≥500cp loss) that ADR 013's traps occupy. This is the first ground-truth
number in the project about what the opponent model is supposed to predict, and it was
adopted as Plan 010's calibration anchor after review.

## What was measured

Phase 0 parameterised both instruments behind [`opponent_choice.py`](../../research/scripts/move_selection/opponent_choice.py) and confirmed
the default path reproduces ADR 014 to the digit (truncated view: median 0.0000, starved
120/120, in support 29/120 = 24.2%). Phase 1 then measured all three models on the same
120 positions, rating 1500, 300s of 300+0, depth 12.

**Weight on the trap-springing reply, untruncated policy:**

| model | median | mean | max | ≥0.023 | ≥0.01 | in support | verdict |
|---|---:|---:|---:|---:|---:|---:|---|
| `StockfishNoise` (ADR 014) | 0.0000 | 0.0000 | 0.0009 | 0/120 | 0/120 | 120/120 | FAIL below |
| `MaiaOpponent` | **0.0009** | 0.0342 | 0.4642 | **24/120** | 28/120 | 120/120 | **FAIL below** |
| `TemptedNoise` | **0.0000** | 0.0060 | 0.3336 | 3/120 | 4/120 | 120/120 | **FAIL below** |

The pre-registered criterion was median weight in **[0.01, 0.10]**, a band an order of
magnitude either side of the 2.3% human rate. **All three models fail below it.** Under
Plan 010 Phase 1 that reads: stop, write this ADR, and closure is *not* earned.

Two predictions were recorded in the plan before measuring. Maia was predicted at
0.02–0.03 and passing; it came in at 0.0009, ~25× below. `TemptedNoise` was predicted to
fail on the arithmetic `exp(-100/20.5) ≈ 0.008`; it failed, at mean 0.0060.

## The criterion was the wrong statistic

Maia's weights are **bimodal**, and a median cannot express that:

| weight on bait | positions | share |
|---|---:|---:|
| ~zero | 7 | 5.8% |
| <0.001 | 56 | 46.7% |
| 0.001–0.01 | 29 | 24.2% |
| 0.01–0.023 | 4 | 3.3% |
| 0.023–0.1 | 12 | 10.0% |
| >0.1 | 12 | 10.0% |

In **24/120 positions (20%)** Maia puts at least the human severe-bait rate on the trap
reply, at a median of 0.117 within that group, where the bait is typically Maia's
**2nd-ranked** reply (median rank 2, top-1 in 3/24). Maia is not uniformly starved the
way `StockfishNoise` is — it is confident the bait gets taken in a fifth of positions and
confident it does not in the rest. Mean 0.0342 against median 0.0009 is a 38× ratio; the
distribution has no central tendency for a median to report.

**This is a design error in Plan 010's criterion, and it is recorded rather than
rescored.** The band was built on an implicit assumption that a model either represents
the bait or does not, so that a single central statistic would separate the cases. That
assumption is false for a policy network. The failure stands as measured: the read was
pre-registered on the median, the median is 0.0009, and moving to a statistic chosen
after seeing the histogram would be precisely the failure mode pre-registration prevents
(precedent: [ADR 005](005-probability-weighted-trap-metric.md), where a badly-constructed
dispersion criterion was recorded as failed rather than repaired retroactively).

**A retired criterion, for the record.** Plan 010 also carried a *support* criterion —
trap reply present in ≥50% of positions — retired during Phase 0, before any new model
was measured. It did not discriminate: `StockfishNoise` scores 100% support untruncated,
because its support is `engine.candidates(multipv=top_k)` and a `top_k` of 256 returns
every legal reply. The bait is *present* at a weight of 0.00001. Presence is not the
binding property; mass is.

## Evidence against the simple "fix the threshold" reading

One number argues that a repaired criterion would not by itself rescue the objective.
Using the `depth2_rank` carried over from ADR 014's run, the trap reached top-3 in
**1/24** of Maia's high-weight positions against **7/96** of its low-weight ones.

If mass were the missing ingredient, traps should rank where the mass is. They do not —
the association points the other way. The counts are small and the ranking came from the
*wrong* opponent model (`StockfishNoise` scoring), so this is suggestive, not conclusive.
It is the single strongest reason not to treat Plan 010's failure as purely a threshold
artifact, and it is why the next plan tests ranking rather than assuming it.

## Decision

**All three opponent models fail Plan 010's Phase 1 as pre-registered.** Recorded as a
failure, not rescored.

**The move-level objective is NOT closed.** Plan 010's closure condition required a
model *calibrated* to human behaviour that still fails to rank traps. No model tested is
calibrated: `StockfishNoise` and `TemptedNoise` are starved nearly everywhere, and Maia
is bimodal — badly calibrated in a way that is informative rather than fatal. Humans take
severe bait 2.3% of the time with a CI excluding zero, so "no model gives the bait mass"
remains a statement about the models tried.

**Maia is materially different from `StockfishNoise` and that difference is real.** In a
fifth of positions it assigns the bait more probability than humans actually exhibit. No
`StockfishNoise` configuration reaches 0.023 in a *single* position at any temperature
(ADR 014's sweep, up to 60× fitted). This is the first opponent model in the project that
can represent a trap at all.

**Phase 2 is not run under Plan 010.** Its entry condition — a model passing Phase 1 —
is not met, and running it anyway would be selecting an analysis after seeing the data.
The question Phase 2 exists to answer is instead re-posed with a criterion built for the
measured distribution, in Plan 011.

## Alternatives considered

- **Rescore Maia against a fraction-above-threshold statistic and call it a pass.**
  Rejected. The statistic would have been chosen after seeing the histogram it was
  designed to fit. It becomes legitimate only pre-registered in a new plan, which is
  what Plan 011 does.
- **Run Phase 2 on the 24 high-weight positions as an exploratory follow-up.** Rejected
  on power. n=24 is the same trap ADR 014 caught at n=30, where McNemar could not produce
  *p* < 0.25 regardless of outcome. The result would not be interpretable in either
  direction.
- **Declare the objective closed.** Rejected. Plan 010's closure row requires a
  calibrated model; none of the three is calibrated. Closure on an uncalibrated null
  would be the fifth instance of this project's recurring failure shape (ADR 002's
  argmax, 003's severity leak, 004's reply support, 013's first probe).
- **Fit `TemptedNoise`'s `temptation_cp` and re-measure.** Deferred, per Plan 010 §9.
  Its failure was predicted quantitatively and is uninteresting on its own; Maia's
  bimodality is the finding worth pursuing first.
- **Move to Maia-2/Maia-3 now.** Deferred. Maia-1's support is not the problem — it puts
  ample mass on the bait in 20% of positions. Whether that mass converts into correct
  rankings is answerable with the weights already on disk, and it should be answered
  before paying for a model upgrade.

## Consequences

**Established:** opponent-model support starvation is a `StockfishNoise` property, not a
general one. ADR 014's diagnosis was correct about its model and does not generalise.
Maia gives the bait ≥ the human rate in 20% of positions.

**Established:** the ADR 013 trap population is not homogeneous with respect to human
plausibility. Roughly a fifth of the traps are ones a rating-conditioned human model
expects to work; the rest it does not. Every prior measurement pooled them.

**Design error carried forward:** a single central statistic is the wrong instrument for
a policy-network weight distribution. Any future criterion on these weights should be
specified as a fraction above a threshold, and should be checked against a histogram
before it is pre-registered.

**Open, and now the sharpest question in the project:** in the positions where the
opponent model *does* expect the bait to be taken, does the practical scorer rank the
trap? The 1/24-vs-7/96 signal says possibly not, on `StockfishNoise` rankings and small
counts. Plan 011 answers it under Maia with a
pre-registered criterion.

**Sample ceiling to plan around:** `data/trap_probe.json` yields 188 unique FENs under
the standard filter (`legal_moves >= 8`, `apparent_cp > -9000`, `rank > 5`), of which 120
are used here. At Maia's measured 20% high-weight rate the full pool contains roughly 37
high-weight positions. That is the binding constraint on any subgroup analysis, and it is
why Plan 011 stratifies rather than filtering.

**Artifacts:** `data/trap_weight_diagnostic_maia.json` and
`..._tempted_noise.json` carry per-position weights, reply ranks, support sizes, and both
truncated and untruncated views, so Plan 011 re-scores exactly these positions without
re-measuring.
