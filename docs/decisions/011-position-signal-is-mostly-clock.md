# 011 — The position-level signal is mostly clock advantage; a real remainder survives

**Date:** 2026-08-01
**Status:** accepted
**Amends:** [ADR 009](009-score-decomposition.md) — the AUC 0.820 figure stands as
measured but is largely attributable to a confound it did not test for

## Context

[ADR 009](009-score-decomposition.md) established that practical score separates
escapes from severity-matched controls at AUC 0.820 in scramble, and that the signal
is position-level rather than move-level.
[ADR 010](010-move-level-objective-dead.md) then closed the move-level objective, and
named the position-level signal as the project's strongest surviving finding — the
basis for a possible product.

Before designing anything on it, the signal was checked against trivial baselines.
This is the check that should have preceded ADR 009's framing: severity matching
([ADR 007](007-severity-matched-controls.md)) equalised the groups on *evaluation*,
and deliberately on nothing else.

## The measurement

Trivial features on the same severity-matched scramble sample, n = 400/400:

| feature | AUC (scramble) | AUC (comfortable) |
|---|---:|---:|
| **clock advantage (`stm_clock − opp_clock`)** | **0.808** | 0.519 |
| `opp_clock` alone | 0.207 | 0.448 |
| `ply` | 0.590 | 0.516 |
| `pressure` | 0.551 | 0.451 |
| `eval_cp` | 0.498 | 0.497 |
| `stm_clock` alone | 0.496 | 0.468 |
| rating advantage | 0.483 | 0.545 |
| practical score (for comparison) | 0.822 | 0.589 |

**A single subtraction of two numbers already in the PGN scores 0.808, against the
full Stockfish-plus-win-probability pipeline's 0.822.**

The mechanism is visible in `opp_clock` at 0.207: escapes overwhelmingly occur when
the *opponent* is short of time. Stratifying by clock advantage shows how completely
it determines group membership:

| clock-advantage quartile | escapes | controls | escape rate |
|---|---:|---:|---:|
| lowest | 34 | 167 | 17% |
| second | 62 | 152 | 29% |
| third | 152 | 45 | 77% |
| highest | 152 | 36 | 81% |

## What survives the confound

Practical score was re-measured *within* clock-advantage strata, holding the confound
fixed:

| stratum | n (esc/ctl) | practical-score AUC |
|---|---:|---:|
| lowest | 34/167 | 0.562 |
| second | 62/152 | 0.648 |
| third | 152/45 | 0.676 |
| highest | 152/36 | 0.590 |
| **pooled** | | **0.626** |

**The headline 0.822 collapses to 0.626 once clock advantage is controlled for.**

But 0.626 is not chance. It exceeds the residual clock effect measured the same way
(clock advantage pooled within its own strata: 0.552), and sits roughly **5 standard
errors** above 0.5 at these counts. There is genuine position-level signal beyond the
clock — it is simply a fraction of what the headline implied.

**The comfortable regime corroborates this, and has no clock confound at all.** Its
strongest free feature is rating advantage at only 0.545, and practical score holds
0.559 within rating strata against a 0.496 residual — weaker than scramble, but still
2.4 SE above chance. Two regimes with different confounds both leave a small positive
remainder, which is what a real-but-modest effect looks like.

| regime | strongest free feature | unconditional | within strata | residual |
|---|---|---:|---:|---:|
| scramble | clock advantage (0.808) | 0.822 | **0.626** | 0.552 |
| comfortable | rating advantage (0.545) | 0.589 | **0.559** | 0.496 |

## Decision

**Amend the interpretation of ADR 009's headline, and do not build a product on
0.820.** The number is correct as measured; the framing that it represented
swindleability detection was not tested against the obvious alternative and does not
survive it. A "swindleability detector" that is 80% a clock comparison would be, in
substance, a flag-risk indicator wearing a chess-analysis costume — and shipping it
as the latter would misrepresent what it does.

**Record 0.626 as the honest effect size** for practical score as a position-level
signal, conditional on clock advantage.

**Do not start product design in this pass.** ADR 010 freed the project from the
move-level objective and this ADR shrinks the surviving finding by roughly two
thirds. Whether a 0.626 signal — beating a free baseline of 0.552 — justifies a
product is a genuine judgement call, and it is the user's, not one to be settled by
proceeding as though the earlier framing still held.

## Alternatives considered

- **Build on 0.820 as ADR 009 reported it.** Rejected. It would have shipped a clock
  comparison as chess analysis. This is exactly the class of error ADR 002 recorded
  (a number determined by construction) and ADR 003 recorded (a leak the groups were
  never matched on) — the third instance in this project, and the check cost minutes.
- **Declare the whole signal an artifact and stop.** Rejected as over-correction. The
  within-stratum 0.626 is 5 SE above chance and beats the residual clock baseline; it
  is small, not absent.
- **Re-sample with clock-matched controls, as was done for severity.** Not rejected —
  this is the right next measurement *if* the signal is pursued. It would give a
  clean effect size rather than a stratified approximation, and the machinery already
  exists in `match_on_severity()`. It is deferred only because the product decision
  should come first.
- **Report the stratified 0.626 as the new headline without qualification.** Rejected
  as premature precision. Four strata over a confound that spans the sample this
  strongly is an approximation; clock-matched sampling is what would license a firm
  number.

## Consequences

**Corrected:** the project's strongest surviving claim drops from AUC 0.820 to
0.626 conditional on clock. ADR 009's decomposition (position-level, not move-level)
is unaffected — that finding was about *where* the variance sits, and it stands.

**Established:** clock advantage alone predicts escapes at 0.808 in scramble. That is
itself a legitimate finding, and a free one, but it is a statement about time
management rather than about swindles.

**Unchanged:** ADR 010's closure of the move-level objective. Nothing here revives it.

**Open, and now the user's call:** whether a 0.559–0.626 position-level signal over
free baselines of 0.496–0.552 is worth building on. If yes, the first step is
clock-matched sampling for a clean effect size, not product design.

[`baseline_features.py`](../../research/scripts/move_selection/baseline_features.py) reproduces this check on any sample and reports the
strongest free feature automatically, so a future signal claim can be tested against
its baseline in one command rather than by hand.
