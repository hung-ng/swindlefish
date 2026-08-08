# 010 — No temperature buys ranking headroom; the move-level objective is dead at depth 1

**Date:** 2026-08-01
**Status:** accepted; scope reopened by
[013](013-two-move-traps-exist-outside-top-five.md) — the finding below stands
exactly as measured, but "at depth 1 over top-5 candidates" turns out to be
load-bearing: 42.2% of losing positions contain a two-move trap, and 85.4% of those
sit outside the top five

## Context

[ADR 008](008-gate-rerun-fair-test.md) measured why the top-three margin collapsed:
at the fitted parameters the reply distribution is sharp (mean top-reply probability
0.673, entropy 0.834 nats against 2.996 for uniform), and a near-deterministic
opponent makes expected score approach a monotone function of the move's own
evaluation. [ADR 009](009-score-decomposition.md) then found a real move-level signal
in scramble — escape positions carry ~2× the within-position score spread of controls
— suppressed by that sharpness.

That left one hypothesis worth testing before spending an external dependency: the
fitted `T` maximises *reply likelihood*, and was never chosen to maximise *ranking
quality*. ADR 006 had already shown these differ — the flatter hand-set values gave
+4.8pp uplift while predicting replies worse.

Plan 005's follow-on pre-registered the
read before measuring: a point must reach the unchanged **+15pp** §7 margin at a cost
under **0.10 nats/move** of held-out reply likelihood — roughly a third of the total
+0.2825 nats that fitting bought over the hand-set values.

`base_cp = 20` was confirmed optimal on held-out as well as training data (−2.3423,
worse at both 15 and 30), so the sweep is anchored to a reference that generalises
rather than a train-set artifact.

## The measurement

Nine multipliers on the fitted `base_cp`, both severity-matched samples, 400 escapes
each, reply width 20. Cost and benefit on the same grid.

| ×mult | base_cp | held-out LL | cost/nats | margin (primary) | margin (scramble) |
|---:|---:|---:|---:|---:|---:|
| 1.0 | 20 | −2.3423 | 0.0000 | +0.3% | +1.0% |
| 1.5 | 30 | −2.3814 | 0.0391 | +1.2% | +1.2% |
| 2.0 | 40 | −2.4457 | 0.1033 | +1.7% | +1.7% |
| 3.0 | 60 | −2.5582 | 0.2158 | +2.7% | +2.5% |
| 4.5 | 90 | −2.6630 | 0.3207 | +3.0% | +1.7% |
| 7.0 | 140 | −2.7567 | 0.4144 | **+3.7%** | +2.0% |
| 10.0 | 200 | −2.8170 | 0.4747 | +2.7% | +3.0% |
| 20.0 | 400 | −2.8904 | 0.5481 | +1.5% | +2.2% |
| 50.0 | 1000 | −2.9391 | 0.5967 | +1.2% | **+3.2%** |

**The margin never exceeds +3.7% anywhere on either curve, against +15pp required.**
The best point on each is ~11.5pp short.

**The whole effect is within noise.** At 400 escapes the standard error of a top-three
rate is ~2.5pp, so distinguishing two points on the curve needs ~5pp. The *entire*
range of margin variation across the sweep is 3.5pp (primary) and 2.2pp (scramble).
The apparent peak-then-decline in the primary arm — rising to +3.7% at ×7 then falling
to +1.2% at ×50 — is therefore not a real shape, and this ADR does not claim it is.
The honest statement is that **temperature has no detectable effect on ranking
quality**, in either direction, at any setting tested.

Meanwhile the cost is unambiguous and large: flattening 50× destroys 0.60 nats/move,
more than twice what fitting ever bought.

## Decision

**The move-level objective is dead at depth 1 over Stockfish's top five candidates.**
Sharpness was a real mechanism (ADR 008) but a small one. Removing it — to the point
of destroying the opponent model's calibration entirely — does not move the ranking.

**Retire `design.md` §3's move-recommendation framing as an empirical claim.** The
project set out to answer "which move here gives a human the best practical chance?"
and the answer, at this depth and candidate width, is *the same move Stockfish
already names*. This is the outcome Plan 005 wrote out in advance as the one that
would retire the framing, and it occurred.

**Do not adopt ChessMimic.** Plan 005 reserved a branch where the trade existed but
cost too much, and said that branch was when ChessMimic would earn its dependency
risk. That is not the branch that occurred. The margin does not reach +15pp *at any
cost*, so a better-calibrated opponent model has no headroom to unlock — it would be
adopted to sharpen a distribution whose sharpness has just been shown not to matter.

**Do not change the §7 gate.** It stays failed at its pre-registered thresholds. No
threshold has moved at any point in this sequence, and none moves now.

## What survives

The position-level signal from [ADR 009](009-score-decomposition.md) is untouched by
this result and remains the project's strongest finding: practical score separates
escape positions from severity-matched controls at **AUC 0.820** in scramble, against
a Stockfish-eval baseline of 0.498. That is a real, honestly measured signal for
*"is this position one a human escapes from?"* — a question that does not require
out-ranking Stockfish.

The probability-weighted trap metrics also discriminate weakly (`trap_ev` 0.528,
`trap_mass` 0.546 primary; 0.589 and 0.546 scramble) against the same baseline.

## Alternatives considered

- **Extend the sweep past ×50.** Rejected. At ×50 the reply distribution is nearly
  uniform over 20 moves and the margin is +1.2%/+3.2%; there is no mechanism by which
  further flattening helps, and the curve is already flat within noise.
- **Try depth 2+ or a wider candidate set.** Not rejected on evidence — genuinely
  untested, and explicitly out of scope for Plan 005. This ADR's claim is scoped to
  "depth 1 over top-5 candidates" precisely because that is what was measured. A
  future plan may revisit it, but it is a new hypothesis needing its own
  pre-registration, not a rescue of this one.
- **Read the primary arm's ×7 peak as a real optimum and ship it.** Rejected. A 3.5pp
  range against a 5pp resolution is noise, and selecting the high point of a noisy
  curve after seeing it is the precise failure mode this project has now avoided four
  times (ADRs 003, 005, 008, and Plan 004's discarded criterion).
- **Report the sweep as inconclusive rather than negative.** Rejected as
  under-claiming. "No setting reaches within 11pp of the threshold, and the variation
  is within noise" is a conclusive negative about the tested space, not an absence of
  evidence.

## Consequences

**Settled:** three successive explanations for the gate failure — narrow reply
support (ADR 004), a probability-blind trap metric (ADR 005), and reply-model
sharpness (this ADR) — have each been tested and rejected. Combined with fitted `T`,
measured calibration (ADR 006) and severity-matched controls (ADR 007), the
instrument has been exonerated on every axis anyone identified. The objective itself
does not work at this depth.

**Reframed:** swindlefish has a defensible product hypothesis — position-level
swindleability detection — and no longer has an evidence-backed move-recommendation
one. Whether to build the former is a scoping decision, not a measurement question.

**Freed:** ChessMimic, expectimax depth 2+, and the §6 report block are no longer
blocked on this line of investigation. They are simply not justified by it either.

**Next evidence needed:** none, for this hypothesis. It is closed. Any continuation
is a new question — most plausibly whether depth 2+ or a wider candidate set changes
the answer, which would need its own plan and its own pre-registered gate.
