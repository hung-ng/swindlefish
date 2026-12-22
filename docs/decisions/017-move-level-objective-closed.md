# 017 — The move-level objective is closed: the divergent region is empty

> Under review: the "engine rank" used below was Maia's own rank; with Stockfish's, 30 of 188 positions are divergent. See [ADR 024](024-divergence-flag-read-maia-not-stockfish.md).

**Date:** 2026-08-03
**Status:** under review (see ADR 024)
**Closes:** the move-level objective, across depths 1–2, widths 5–20, three opponent
models, and every temperature tested. Supersedes the scoping in
[ADR 010](010-move-level-objective-dead.md), whose conclusion was correct but whose stated
scope was too narrow to justify closure at the time.
**Aborts:** Plan 012 at its pre-registered Phase 0
falsification point, before any sampling was paid for.

## Context

swindlefish's founding premise: when you are losing, the move giving a *human* opponent the
best chance to go wrong differs from the engine's choice. The pre-registered §7 gate
required the played escape move in swindlefish's top three ≥15
percentage points more often than in Stockfish's, with practical AUC ≥ 0.60. It has been
run twice and failed twice, most recently at **+0.3pp** on a sound instrument
([ADR 008](008-gate-rerun-fair-test.md)).

Eight candidate explanations for that failure have now each been tested and rejected:

| # | explanation | verdict | ADR |
|---|---|---|---|
| 1 | narrow reply support | rejected | [004](004-trap-support-not-the-cause.md) |
| 2 | probability-blind trap metric | rejected | [005](005-probability-weighted-trap-metric.md) |
| 3 | hand-set temperature | rejected | [006](006-fitted-temperature-and-calibration.md) |
| 4 | unmatched controls | rejected | [007](007-severity-matched-controls.md) |
| 5 | reply-model sharpness | rejected | [010](010-move-level-objective-dead.md) |
| 6 | search depth and candidate width | rejected | [014](014-opponent-support-excludes-the-tempting-move.md) |
| 7 | opponent-model support for the bait | rejected | [015](015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md), [016](016-bait-mass-lift-is-engine-rank-in-disguise.md) |
| 8 | **the engine/human divergent region** | **rejected here** | this |

[ADR 016](016-bait-mass-lift-is-engine-rank-in-disguise.md) declined closure on principled
grounds: Plan 011's 4.53× lift was confounded by a free feature (the bait's rank in
Stockfish's own reply list), and a confounded contrast is not a fair test. It named the
remaining question precisely — *does the scorer rank traps where the human model and the
engine genuinely disagree?* — and noted only 6 of 188 positions showed that divergence.

Plan 012 was written to go and find more, with a
budget of roughly 4,700 newly sampled positions (~a day of streaming and probing) and a
pre-registered abort threshold of 30 divergent positions. Its **Phase 0 was a
known-positive check on data already on disk**, placed before the sampling precisely so
that a day of compute would not be spent on an untested premise.

Phase 0 falsified the premise.

## What was measured

All three findings come from `data/trap_weight_diagnostic_maia_188.json` and
`data/depth2_sanity_maia_188.json`, already produced under Plan 011. No new compute.

**Divergence is defined** as Maia bait weight ≥ 0.023 (the measured human severe-bait rate,
`data/human_bait_rate.json`) *and* the bait outside Stockfish's top 3 (ADR 016's baseline
stratifier). Both thresholds were fixed in Plan 012 §4 before this measurement.

**1. The scorer ranks the trap in none of the divergent positions.**

| divergent position | Maia weight | engine rank of bait | depth-2 rank of trap |
|---|---:|---:|---:|
| 1 | 0.0439 | 4 | 4 |
| 2 | 0.0264 | 4 | 4 |
| 3 | 0.0390 | 5 | 5 |
| 4 | 0.0519 | 6 | 7 |
| 5 | 0.0324 | 6 | 12 |
| 6 | 0.0285 | 5 | 18 |

**0/6 in the top three.** The traps are in the candidate list in 6/6 cases, so this is not
structural blindness — the scorer sees them and declines to rank them.

**2. The divergent region is a threshold artifact, not a population.** Every one of the six
baits sits at engine rank 4, 5 or 6 — immediately outside the top-3 cut. Moving the cut
dissolves the population entirely:

| engine-rank cut | divergent positions |
|---|---:|
| > 3 | 6/188 |
| > 5 | 2/188 |
| > 10 | **0/188** |
| > 20 | **0/188** |

There is no position in the pool where Maia puts real mass on a bait that Stockfish ranks
outside its top ten. Where the human model is confident about a bait, the engine has that
reply near the top of its own list.

**3. The divergent cases are weak on the other axis too.** Median Maia weight 0.0357 among
the six, against 0.2070 among the 26 convergent high-mass positions — roughly 6× lower.
They are marginal on both criteria simultaneously, which is what one expects of cases
produced by a cut rather than by a phenomenon.

## Decision

**The move-level objective is closed.** Not "dead at depth 1" (ADR 010's scoped wording),
but closed across every configuration this project can construct: depths 1–2, candidate
widths 5–20, reply widths 5–20 and untruncated, three opponent models (`StockfishNoise`,
`TemptedNoise`, `MaiaOpponent`), fitted and swept temperatures up to 60× fitted, and
severity-matched controls.

**Plan 012 is aborted at Phase 0** and no sampling is run. Its abort condition was written
before the check and is met on its own terms.

**The closure is earned, not assumed.** ADR 016 withheld closure because the contrast was
confounded and a fair test had not been run. The reason that objection no longer holds is
not that a fair test was passed — it is that **the unconfounded region does not exist**.
Removing the confound removes the sample. There is no configuration left in which the
question could be asked differently.

**What is *not* claimed.** This does not say two-move traps are unreal —
[ADR 013](013-two-move-traps-exist-outside-top-five.md) found them in 42.2% of losing
positions and nothing here touches that. It says that in this trap population, a human
opponent model carries essentially no information about bait attractiveness that the
engine's own ranking does not already carry. The traps are real; the *modelling advantage*
is not.

## Alternatives considered

- **Run Plan 012's Phase 1 anyway.** Rejected. Phase 0 established that the population
  being sampled for does not exist at any rank cut, so a 6× larger sample multiplies zero.
  A day of streaming against a falsified premise is the spend the phase ordering exists to
  prevent.
- **Loosen the divergence definition** (e.g. bait mass ≥ 0.01, engine rank > 2). Rejected.
  It would manufacture a population by moving a threshold after seeing the data — the exact
  failure mode pre-registration prevents, and the reason ADR 015 recorded rather than
  rescored Plan 010's criterion. The rank sensitivity table shows the direction of travel
  regardless: loosening the *rank* cut shrinks the count to zero.
- **Try Maia-2/Maia-3.** Rejected as a route to reopening. The finding is about the
  *sample*, not the model's quality: there are no positions where a better human model
  could disagree with the engine, because the baits Maia is confident about are baits
  Stockfish already ranks highly. A sharper human model does not create divergence.
- **Keep the objective open pending a differently-constructed trap population.** Considered
  seriously and rejected on honesty grounds. ADR 013's traps are engine-found by
  construction, so a differently-sourced population is conceivable — but no such source has
  been identified in five plans, and holding a research question open against an
  unspecified future instrument is indistinguishable from not closing it. Recorded in
  Consequences as the one thing that could reopen this.

## Consequences

**Established:** Maia's confidence about a bait and Stockfish's evaluation of it are, in
this population, close to the same signal. Any future opponent-model work should treat
"does this model disagree with the engine?" as the first question, not the last — it was
asked eighth here, and it was the one that mattered.

**Established:** depth 2 never beat depth 1 under any opponent model (+2.5pp *p*=0.51,
ADR 014; −2.1pp *p*=1.0, ADR 016). `DEFAULT_SEARCH_DEPTH` stays 1. The depth-2 expectimax
implementation is correct and is kept, unused.

**What survives:** the position-level signal — AUC 0.589 on near-mate scrambles with every
free feature confirmed uninformative ([ADR 012](012-clean-effect-size.md)). It answers "is
this position worth fighting in", not "which move should I play". It has never been
gate-tested as a product and is the only live research direction left.

**What would reopen this:** a trap population sourced other than by engine search. Every
trap measured in this project was found by Stockfish, so the population is biased toward
engine-visible traps by construction, and that bias is a plausible cause of the very
convergence documented here. Identifying such a source is an open problem, not a plan.

**Methodological finding worth carrying forward.** Six instrument defects in this project
produced confident, wrong numbers before being caught (ADR 002's argmax, 003's severity
leak, 004's reply support, 013's first probe, Plan 010's median criterion, ADR 016's
`score_margin`). Two research-level results also shrank under baseline checks: ADR 011's
0.820 → 0.589, and ADR 016's 4.53× → confounded. The disciplines that caught these —
pre-registration, known-positive checks before spending, mandatory free-baseline
comparison, and cheap falsification points ordered before expensive phases — are the
reason this closure can be trusted. Plan 012's Phase 0 cost minutes and saved a day.

**Artifacts:** `data/trap_weight_diagnostic_maia_188.json` (bait weights, engine ranks,
divergence flags), `data/depth2_sanity_maia_188.json` (depth-1 and depth-2 ranks),
`data/human_bait_rate.json` (the 2.3% ground truth), `data/trap_probe.json` (ADR 013's
traps). [`trap_weight_diagnostic.py`](../../research/scripts/move_selection/trap_weight_diagnostic.py) carries the divergence flag and its thresholds
as named constants.
