# 008 — The re-run gate fails, and this time the question was actually asked

**Date:** 2026-08-01
**Status:** accepted
**Supersedes:** [ADR 003](003-practical-scoring-gate.md) — same verdict, sound instrument

## Context

[ADR 003](003-practical-scoring-gate.md) failed the pre-registered §7 gate but could
not say whether the objective was weak or the instrument was blunt. Four defects were
found and fixed since, each with its own measurement:

| ADR | defect | fixed |
|---|---|---|
| [004](004-trap-support-not-the-cause.md) | reply support too narrow to contain a blunder | widened 5 → 20 (and the support *diagnosis* falsified) |
| [005](005-probability-weighted-trap-metric.md) | `trap_value` blind to `P(blunder)` | `trap_ev`, `trap_mass` added |
| [006](006-fitted-temperature-and-calibration.md) | `T` hand-set; clock axis flat; Test 0 never run | fitted (+0.2825 nats held-out); ECE 0.0110 |
| [007](007-severity-matched-controls.md) | controls more severe than escapes | nearest-neighbour matched; eval AUC 0.639 → 0.497 |

The gate was then re-run at **unchanged thresholds**, on 800 severity-matched
positions, with the fitted temperature and reply width 20.

## The measurement

| metric | Plan 002 (ADR 003) | this run | required |
|---|---:|---:|---:|
| Stockfish top-3 | 74.1% | 74.0% | — |
| swindlefish top-3 | 78.8% | 74.2% | — |
| **top-3 margin** | +4.8pp | **+0.3pp** | **≥ +15pp** |
| practical AUC | 0.650 | **0.582** | ≥ 0.600 |
| Stockfish-eval AUC | 0.639 | **0.497** | ≈ 0.500 |
| delta AUC | 0.575 | 0.497 | — |
| `trap_ev` AUC | — | 0.528 | — |
| `trap_mass` AUC | — | 0.546 | — |

Per exact time control, practical AUC ranges 0.513 (600+5) to 0.679 (900+10, n=37).

**The gate fails on both criteria.**

## What is different this time

**The AUC column is readable for the first time.** Stockfish's evaluation now scores
0.497 — genuinely uninformative, as the gate assumes. Plan 002's practical AUC of
0.650 sat on a leaking baseline of 0.639, so its real margin over evaluation was
+0.011. This run's 0.582 sits on 0.497, a margin of **+0.085**. The lower headline
number is the more meaningful result: practical score does separate escapes from
controls beyond what evaluation supplies. It just does not reach the pre-registered
0.600.

**The trap metrics discriminate, weakly.** `trap_ev` 0.528 and `trap_mass` 0.546
against a 0.497 baseline. ADR 005 was careful to claim only that these metrics
*move*, not that they *discriminate*; this is the first evidence on the second
question, and it is positive but small.

**The top-3 margin collapsed, from +4.8pp to +0.3pp.** This is the headline failure
and it moved the wrong way. The cause was measured rather than guessed.

## Why the ranking collapsed onto Stockfish's

The fitted temperature is *sharp*. On 40 escape positions at the fitted parameters
(base 20, slope 0.00025, gain 2.5) the reply distribution has:

- mean top-reply probability **0.673** (median 0.634)
- mean entropy **0.834 nats**, against 2.996 for uniform over 20 replies
- a top reply above 0.9 in **17 of 40** positions

When the opponent is modelled as near-deterministic, the expected score after a move
approaches a monotone function of that move's own evaluation, and the practical
ranking necessarily converges on the engine ranking. That is exactly what +0.3pp
looks like.

The important point: **this sharpness was fitted on held-out human moves, not
chosen.** ADR 006 hand-set values were flatter and produced +4.8pp; the fitted values
explain human replies better (+0.2825 nats/move) and produce +0.3pp. The model that
better predicts what humans play is the model that finds fewer swindles.

## Decision

**Record the gate as failed on a sound instrument, and stop before a product.** The
+15pp criterion is missed by 14.7 percentage points. No threshold moves; ADR 003's
prohibition on adjusting a pre-registered gate after seeing results applies unchanged
here, and applies with more force now that the result is trustworthy.

**Supersede ADR 003 as to interpretation, not verdict.** ADR 003 said "practical
scoring does not beat engine ranking at Plan 002 defaults" and flagged that it could
not distinguish a weak objective from a blunt instrument. That distinction is now
resolved: the instrument was blunt in four separate ways, all four are fixed, and the
objective is still weak. Plan 003's third outcome row — *"a fair test that fails is a
real result and materially more valuable than Plan 002's"* — is the one that
occurred.

## Alternatives considered

- **Report the practical AUC of 0.582 over a 0.497 baseline as a partial success.**
  Rejected as a gate outcome; recorded as a finding. The gate requires 0.600 *and*
  +15pp, and the ranking criterion failed by two orders of magnitude more than the
  AUC one.
- **Revert to the hand-set temperature, which produced +4.8pp.** Rejected, and it is
  worth naming why: selecting the opponent model that flatters the result, over the
  one that better predicts human moves, is fitting the instrument to the desired
  answer. The fitted values won on held-out likelihood and stay.
- **Blame the sharpness on the ~17pp high-confidence overconfidence (ADR 006).** Not
  supported. That defect would make the model *too* confident in its top reply, which
  is directionally consistent, but it affects 1% of predictions and cannot account
  for a mean top-reply probability of 0.673.
- **Run the secondary scramble arm before deciding.** It is exploratory by
  construction and carries no pass/fail. Its sample is also 68.2% mate-saturated
  ([ADR 007](007-severity-matched-controls.md)), so it cannot rescue a primary result.

## Consequences

**Established, and this is the real product of the work:** at depth 1, over
Stockfish's top-5 candidates, with a reply model calibrated to human play, practical
scoring does **not** meaningfully re-rank moves against engine ranking. The
counter-hypothesis that the earlier failure was instrumental has been tested and
rejected.

**A genuine, small signal exists.** Practical score separates escapes from controls
at +0.085 over an uninformative baseline, and the probability-weighted trap metrics
carry +0.03 to +0.05. This is not nothing, and it is not enough.

**The identified next variable is the opponent model, not the objective.** The
mechanism is now specific: a reply distribution sharp enough to predict human moves
well is too sharp to make traps pay. ChessMimic — held back by
Plan 003 precisely so it would not be changed at
the same time as the support — is now the *identified* next variable rather than a
guess, and it targets exactly this. Whether a model with real support over legal moves
and native clock conditioning is simultaneously well-calibrated *and* flat enough to
surface traps is the open empirical question.

**Blocked, unchanged:** a user-facing product, and any claim that swindlefish finds
better human-facing moves than Stockfish.
