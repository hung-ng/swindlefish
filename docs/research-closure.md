# Research closure: what swindlefish set out to do, and what it found

**Date:** 2026-08-03
**Status:** the move-level objective is closed ([ADR 017](decisions/017-move-level-objective-closed.md))

This document narrates the whole arc in one place. The [ADRs](decisions/) are the record of
individual decisions; this is the story they add up to, written for whoever picks the
project up next — most likely a future version of the person who wrote it.

It is a **negative result reported in full.** The founding hypothesis was tested, failed a
pre-registered gate twice, and was closed; eight explanations for the failure were each
tested and rejected. What survived is the win-probability curve the review tool ships on.

> Under review: the closure rests on ADRs 016 and 017, which
> [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) put under review.
> Their "Stockfish rank" was Maia's own rank. With Stockfish's, 30 of 188 positions are
> divergent.

---

## The premise

Every mainstream engine answers one question: *what is the outcome of this position under
perfect play?* That is the wrong question for a human. A 1200-rated player with 45 seconds
is not facing perfect play; they are facing another 1200 with 45 seconds.

So: you are down a rook. Stockfish says move A is −6.5 and move B is −8.0. But move B sets
a trap a club player walks into some fraction of the time, and if they don't fall for it
you were losing anyway. The hypothesis was that **the move giving a human the best
practical chance differs from the engine's choice**, often enough and by enough to be
worth computing.

The objective was written down as:

```
maximize:  P(win) + 0.5 × P(draw)      against a modelled human on a real clock
```

and the test was pre-registered in `design.md` §7: the played escape move should appear in
swindlefish's top three **≥15 percentage points** more often than in Stockfish's, with
practical AUC ≥ 0.60.

## The answer

**The gate was run twice and failed twice** — most recently at **+0.3pp** against the
+15pt bar, on an instrument that had been exonerated first ([ADR 008](decisions/008-gate-rerun-fair-test.md)).

The move-level objective is now closed across every configuration the project can
construct: depths 1–2, candidate widths 5–20, reply widths 5–20 and untruncated, three
opponent models (`StockfishNoise`, `TemptedNoise`, `MaiaOpponent`), fitted and swept
temperatures up to 60× fitted, and severity-matched controls.

> Under review: this closure is ADR 017's. See [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md).

**No pre-registered threshold moved at any point in this project.**

## Eight ways the premise could have survived

Closure took as long as it did because a failed gate has many possible causes, and most of
them are the instrument rather than the hypothesis. Each was tested and rejected on its
own terms:

| # | explanation | verdict | ADR |
|---|---|---|---|
| 1 | narrow reply support | rejected | [004](decisions/004-trap-support-not-the-cause.md) |
| 2 | probability-blind trap metric | rejected | [005](decisions/005-probability-weighted-trap-metric.md) |
| 3 | hand-set temperature | rejected | [006](decisions/006-fitted-temperature-and-calibration.md) |
| 4 | unmatched controls | rejected | [007](decisions/007-severity-matched-controls.md) |
| 5 | reply-model sharpness | rejected | [010](decisions/010-move-level-objective-dead.md) |
| 6 | search depth and candidate width | rejected | [014](decisions/014-opponent-support-excludes-the-tempting-move.md) |
| 7 | opponent-model support for the bait | rejected | [015](decisions/015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md), [016](decisions/016-bait-mass-lift-is-engine-rank-in-disguise.md) |
| 8 | the engine/human divergent region | rejected | [017](decisions/017-move-level-objective-closed.md) |

> Under review: rows 7 and 8 rest on ADRs 016 and 017. See [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md).

Two of these deserve retelling, because they are where the project nearly went wrong in
opposite directions.

### Explanation 6: the scope that was load-bearing

[ADR 010](decisions/010-move-level-objective-dead.md) closed the objective *at depth 1 over
Stockfish's top five* — deliberately scoped, because two assumptions inside it had never
been tested. Depth 1 cannot represent a two-move trap ("I play this, they take, *then* the
tactic appears"), and candidate width had been fixed at five while reply width was widened
to twenty.

A coverage table appeared to settle the width question: 80.5% of played escape moves were
already in the top five. **It could not answer the question it was being used for.**
Coverage measures moves humans played *and won with* — necessarily moves humans **found**.
A strong trap nobody located contributes nothing to it.

[ADR 013](decisions/013-two-move-traps-exist-outside-top-five.md) replaced harvesting with
engine search and found two-move traps in **42.2%** of losing positions, **85.4% of them
outside the top five**, with a *flat* rank distribution — more traps at rank 16 than at
rank 5. The scope really had been doing work, and the project reopened it.

That correction is also where the probe nearly reported the exact opposite of the truth.
The first version modelled the opponent's reply as Stockfish's best move, reasoning that a
trap surviving a perfect opponent is the strict test. But a perfect opponent never falls
for a trap, so the payoff condition was unreachable by construction: best payoff +44cp
against a +100cp bar. That version would have concluded *"two-move traps are rare — stop"*
from an instrument that could never have found one. **What caught it was testing the probe
against Legall's Mate**, a trap known to exist. It returned zero, and the null was traced
rather than trusted.

### Explanation 7 and 8: closure earned by an empty region

> Under review: this section narrates ADRs 016 and 017 as written.
> [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) found their
> "Stockfish rank" was Maia's. With Stockfish 19's rank, high mass and engine top 3
> coincide in 2 of 32 positions, the divergent region holds 30 of 188, and the scorer
> ranks the trap in its top 3 in 11 of those 30.

Widening to depth 2 and multipv 20 did not rescue the objective, and the reason turned out
to be the opponent model. `StockfishNoise` gave the trap-springing reply a median weight of
**exactly 0.0000**, absent from support in 91/120 positions at any temperature up to 60×
fitted ([ADR 014](decisions/014-opponent-support-excludes-the-tempting-move.md)). Ranking
the opponent's options by *engine quality* removes the tempting move by construction.

Maia was different — bimodal, giving the bait real mass in 24/120 positions and near zero
elsewhere ([ADR 015](decisions/015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md)).
Stratifying on that mass produced a **4.53× lift, p<0.0001**, comfortably past a
pre-registered 3× bar.

**The pass was not claimed.** The mandatory free-baseline check found that the bait's rank
in Stockfish's own reply list separates the outcome *more strongly* (50.0% vs 8.6%,
p=0.000002) and partitions the sample **81%** identically. "Maia puts mass on the bait" was
largely a restatement of "Stockfish also rates the bait highly" — and a reply the engine
ranks second is not *bait* in the sense the trap premise requires.
[ADR 016](decisions/016-bait-mass-lift-is-engine-rank-in-disguise.md) therefore declined
closure on principled grounds: a confounded contrast is not a fair test, and closure
requires the model to be given a fair chance and still fail.

That left one precise question: **does the scorer rank traps where the human model and the
engine genuinely disagree?** A final probe was written to go and find such positions,
budgeting ~4,700 newly sampled positions — about a day of streaming. Its Phase 0 was a
known-positive check on data already on disk, placed before the sampling precisely so a
day of compute would not be spent on an untested premise.

Phase 0 falsified the premise, for minutes of compute:

- the scorer ranks the trap in **0 of 6** divergent positions (and the traps are in the
  candidate list in 6/6, so this is not structural blindness — the scorer sees them and
  declines to rank them);
- every one of the six baits sits at engine rank 4, 5 or 6, immediately outside the top-3
  cut. Raising the cut to >10 leaves **0/188**. There is no position in the pool where
  Maia puts real mass on a bait Stockfish ranks outside its top ten;
- the six carry **6× less** Maia mass than the convergent high-mass positions.

The divergent region is a threshold artifact, not a population. **The closure is earned
rather than assumed: the reason ADR 016's objection lapsed is not that a fair test was
passed, but that removing the confound removes the sample.**

## What survives

**A position-level signal: AUC 0.589** on near-mate scramble positions
([ADR 012](decisions/012-clean-effect-size.md)). It answers *"is this position worth
fighting in"*, not *"which move should I play"*.

That number is what is left of a headline that started at 0.820 — of which **0.808 was
attributable to subtracting two clock readings**
([ADR 011](decisions/011-position-signal-is-mostly-clock.md)). Re-sampled with controls
matched on clock advantage as well as evaluation, every feature available for free from
the PGN is uninformative on the same sample: `ply` 0.523, `stm_clock` 0.513, rating
advantage 0.508, clock advantage 0.507, `eval_cp` 0.500. Roughly +0.09 over chance, with
nothing left to attribute it to.

It has **never been gate-tested as a product**, and is the only live research direction
left.

## What is *not* claimed

Two-move traps are real — 42.2% prevalence, 85.4% outside the top five — and nothing here
touches that. The finding is narrower and more specific: **in this trap population, a human
opponent model carries essentially no information about bait attractiveness that the
engine's own ranking does not already carry.** The traps exist; the *modelling advantage*
does not.

> Under review: this finding is ADR 017's. See [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md).

Humans do take bait, at a rate that was finally measured rather than assumed: over 18,000
human moves, club players take tempting-but-losing captures **3.7%** of the time overall
and **2.3% [1.7%, 3.1%]** in the severe stratum, discriminating by severity (queen 27.8%,
pawn 2.4%). Real, and far rarer than a product would need. That measurement became the
anchor for every later criterion, replacing thresholds set against zero.

## What would reopen this

**A trap population sourced other than by engine search.** Every trap measured in this
project was found by Stockfish, so the population is biased toward engine-visible traps by
construction — and that bias is a plausible cause of the very convergence documented above.

This is an open problem, not a plan. It was considered seriously and rejected as grounds
for holding the objective open, because no such source has been identified in five plans,
and holding a research question open against an unspecified future instrument is
indistinguishable from not closing it.

A sharper human model (Maia-2/Maia-3) does **not** reopen it. The finding is about the
sample, not the model's quality: there are no positions where a better human model could
disagree with the engine, because the baits Maia is confident about are baits Stockfish
already ranks highly.

> Under review: [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) voids
> this argument. Stockfish 19 ranks the bait outside its top 3 in 30 of 188 positions.

## The methodological finding

This is the part most likely to be useful outside this project.

**Six instrument defects produced confident, wrong numbers before being caught:** ADR 002's
argmax, ADR 003's severity leak, ADR 004's reply support, ADR 013's first probe, Plan 010's
median criterion, and ADR 016's `score_margin` (which compared the trap against the
top-ranked move, making the margin ≤0 by construction). In each case the wrong number was
plausible, and in one case it pointed the opposite way from the truth.

**Two research-level results shrank under baseline checks:** 0.820 → 0.589, and 4.53× →
confounded.

> Under review: [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) found
> the 4.53× was never shown to be confounded. The baseline it failed against was Maia's
> own rank.

Four disciplines caught these, and they are the reason the closure can be trusted:

1. **Pre-registration**, including the *caveats*. ADR 016's operative warning — that the
   stratification variable and the scorer share Maia, so a pass would describe Maia's
   self-consistency rather than a model-free fact — was written before the measurement and
   confirmed by it.
2. **Known-positive checks before spending.** Legall's Mate cost minutes and saved the
   project from a backwards conclusion.
3. **Mandatory free-baseline comparison.** Every headline that skipped it shrank later.
4. **Cheap falsification points ordered before expensive phases.** Plan 012's Phase 0 cost
   minutes and saved a day.

One more, learned late and worth stating first next time:

> **Ask "does this model disagree with the engine?" first, not eighth.** It was the
> question that mattered, and it was asked last.

> Under review: point 1's confirmation, point 4's Plan 012 abort and this lesson rest on
> ADRs 016 and 017. Re-run with Stockfish's rank, Plan 012's Phase 0 does not abort. See
> [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md).

A related lesson from [ADR 015](decisions/015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md):
a criterion can be *miscalibrated by construction*. All three opponent models failed a
median-weight band, but Maia's weights are bimodal — a median describes neither mode. That
was recorded as a design error in the criterion rather than rescored, because rescoring
after seeing the data is the failure mode pre-registration exists to prevent. An earlier
review had also caught that the plan's thresholds sat *above* the measured human bait rate
and would have closed the project on a bar no real opponent could clear.

## Artifacts

Every number above was computed from one of four files. They live under `data/`, which is
not committed — the corpus and its derivatives run to hundreds of megabytes — so they are
named here for provenance and regenerated by the scripts in `research/scripts/`.

| what | file |
|---|---|
| bait weights, engine ranks, divergence flags | `trap_weight_diagnostic_maia_188.json` |
| depth-1 and depth-2 ranks | `depth2_sanity_maia_188.json` |
| the 2.3% human ground truth | `human_bait_rate.json` |

> Under review: the "engine ranks" in `trap_weight_diagnostic_maia_188.json` are Maia's.
> Stockfish 19's are in `trap_weight_diagnostic_maia_188_adr024.json`
> ([ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md)).
| ADR 013's traps | `trap_probe.json` |

`DEFAULT_SEARCH_DEPTH` stays 1. The depth-2 expectimax implementation is correct, tested,
and kept unused — it never beat depth 1 under any opponent model (+2.5pp *p*=0.51 under
`StockfishNoise`; −2.1pp *p*=1.0 under Maia).
