# Architecture Decision Records

One file per decision that is expensive to reverse. Format:
`NNN-short-slug.md`, numbered in order.

## When to write one

Write an ADR when a choice is **hard to undo** or when **future-you will ask "why
on earth is it like this?"**:

- Model family for the win-probability curve
- Which Maia generation, and why
- Any change to a pre-registered validation threshold *(always record these —
  moving a threshold after seeing results is exactly the failure mode
  pre-registration exists to prevent, so it must leave a trail)*
- Licence or dependency choices with legal implications

Do **not** write one for reversible implementation details. A function signature is
not an ADR.

## Template

```markdown
# NNN — Title

**Date:** YYYY-MM-DD
**Status:** proposed | accepted | superseded by [NNN](NNN-slug.md)

## Context
What forced a decision. Include the measurement, if one drove it.

## Decision
What was chosen.

## Alternatives considered
What else was on the table and why it lost.

## Consequences
What this makes easy, what it makes hard, what to watch for.
```

## The arc

Read in order, these record one research programme: a founding hypothesis, its
failure, eight explanations tested and rejected, and the smaller thing that
survived.

**The premise.** [001](001-winprob-model-family.md) fits a win-probability curve
conditioned on rating and both clocks. It beats the Lichess formula and Stockfish
WDL on held-out log-loss (0.579 against 0.738 and 0.801), and a Phase 2 measurement
forces a level term the plan had not anticipated: being winning and short of time is
far worse than being losing and short of time is good.

**The gate fails.** [003](003-practical-scoring-gate.md) runs the pre-registered §7
gate — the played escape move in swindlefish's top three ≥15pp more often than in
Stockfish's. It reaches **+4.8pp**. The threshold is not moved.
[008](008-gate-rerun-fair-test.md) re-runs it on a sound instrument after the
recorded caveats are closed, and it falls further, to **+0.3pp**.

**Six explanations, rejected.** Narrow reply support
([004](004-trap-support-not-the-cause.md)), a probability-blind trap metric
([005](005-probability-weighted-trap-metric.md)), a hand-set temperature
([006](006-fitted-temperature-and-calibration.md)), unmatched controls
([007](007-severity-matched-controls.md)), reply-model sharpness
([010](010-move-level-objective-dead.md)), and search depth and candidate width
([014](014-opponent-support-excludes-the-tempting-move.md)).

**The project checks its own headline, and it shrinks.**
[009](009-score-decomposition.md) reports practical score separating escapes from
controls at **AUC 0.820**. [011](011-position-signal-is-mostly-clock.md) then tests
it against trivial baselines and finds a single subtraction of the two clock
readings scores **0.808** on its own — the headline collapses to 0.626 once clock
advantage is controlled for. [012](012-clean-effect-size.md) re-samples with
clock-matched controls and measures the survivor cleanly: **AUC 0.589**, with every
free feature confirmed uninformative on the same sample.

**The traps are real; the modelling advantage is not.**
[013](013-two-move-traps-exist-outside-top-five.md) finds two-move traps in **42.2%**
of losing positions, **85.4%** of them outside Stockfish's top five. But
[015](015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md) and
[016](016-bait-mass-lift-is-engine-rank-in-disguise.md) show the opponent model
cannot exploit them: a 4.53× lift at *p*<0.0001 **passed its pre-registered
criterion and was refused**, because the bait's rank in Stockfish's own reply list
separates the outcome more strongly (50.0% against 8.6%) and partitions the sample
81% identically.

**Closure.** [017](017-move-level-objective-closed.md) closes the move-level
objective — not by passing a fair test, but by showing the unconfounded region does
not exist. Raising the engine-rank cut past 10 leaves **0 of 188** positions.
Removing the confound removes the sample. It names the one thing that would reopen
it: a trap population sourced other than by engine search.

**What survived, refit.** [018](018-curve-features-v2.md) escalates the curve to
fourteen features after a user-reported bad reading exposes a **14.5pp** regional
error that a passing aggregate gate could not see. Held-out log-loss **0.575**,
re-validated off-corpus on 4,000,032 positions where calibration *improved* to
1.86pp against a 3pp bar.

**One more proxy evaporates.** [019](019-maia-entropy-carries-no-outcome-signal.md)
tests the cheap substitute for narrowness and finds Maia policy entropy scores
**0.2357** log-loss when predicting `threw`, against an intercept-only **0.2357** —
zero information, at
*z* = 0.06 — despite rising monotonically across every `k` bucket. The same measurement
clears narrowness of being time trouble in disguise (`corr` 0.082 with the v2 scramble
term; the gradient holds inside every clock stratum). This leaves direct `k` fitting as
the last plausible route.

**The direct test closes the curve.** [020](020-fitted-narrowness-adds-no-outcome-accuracy.md)
pays for the depth-12 / MultiPV-20 measurement on a deterministic 100,004-position pilot.
Adding fitted `log1p(k)` improves matched held-out log-loss by only **0.000016**, against
the pre-registered **0.0030** continuation bar; its bootstrap interval crosses zero and
its coefficient has *z* = 0.99. The 500k continuation is refused. Narrowness remains a
separate fragility signal, while the fourteen-feature outcome curve is mature absent new
evidence.

**A chess rule bounds the closed curve without refitting it.**
[021](021-mating-material-bounds.md) fixes a 0.23 score for a mating side whose opponent
cannot possibly mate. A position-aware floor/ceiling is applied after prediction; no
feature, coefficient, golden, or accuracy claim moves. An independent 100,004-FEN audit
finds 25 affected rows and a same-row log-loss delta of −0.00003771.

**The fitting rows were misaligned (proposed).** [022](022-eval-alignment-defect.md)
finds that every fitting row carried the eval *after* the move about to be played,
while the app serves decision-time evals. Served that way, the shipped curve scores
**0.58242** with a **4.35pp** worst decile, failing the 3pp bar; a refit on
decision-time evals scores **0.58002** with 1.44pp. The public 0.575 included a one-ply
look-ahead.

**A human look-ahead adds nothing (proposed).** [023](023-one-move-human-lookahead-adds-nothing.md)
tests whether Maia-weighted Stockfish lines one move ahead recover any of that
look-ahead's value on aligned rows. The oracle is worth **−0.0068** on the pre-registered
sample; the gated candidate scores **+0.0018** (CI [−0.0017, +0.0058]), recovering none
of it. The multi-ply rollout study is not run.

**The closure rested on a mislabelled rank.**
[024](024-divergence-flag-read-maia-not-stockfish.md) finds that the "Stockfish rank"
behind 016 and 017 was the bait's rank in Maia's own reply list. With Stockfish 19's
rank, the bait is in Stockfish's top 3 for **2 of 32** high-mass positions, not 26, and
the divergent region holds **30 of 188** positions, not 6, with the scorer ranking the
trap top 3 in 11 of them. 016 and 017 are under review, and the move-level objective
is open again. The ranking shows no depth dependence, so the mechanism is unexplained.
Nothing in the paragraphs above has been rewritten.

**Lichess evals changed scale.** [025](025-curves-fit-on-the-stockfish-16-eval-scale.md)
finds that Lichess's evals moved from Stockfish 16's scale to Stockfish 19's between
August and October 2026, about **1.25** times larger on the same positions. A curve
fitted across the change failed off-corpus at **6.15pp**. Curves are now fitted on the
app's Stockfish 16 scale, and later months are re-scored before they are used.

The same arc is narrated end to end, with the reasoning between the decisions, in
[`research-closure.md`](../research-closure.md).

## Reading orders

- **For the methodology** — the reason this record exists:
  [003](003-practical-scoring-gate.md) (a gate reported as failed) →
  [011](011-position-signal-is-mostly-clock.md) (a headline refuted by its own
  author) → [016](016-bait-mass-lift-is-engine-rank-in-disguise.md) (a passing
  criterion refused) → [017](017-move-level-objective-closed.md) (closure earned
  rather than assumed).
- **For the model that ships** — [001](001-winprob-model-family.md) →
  [018](018-curve-features-v2.md) → [021](021-mating-material-bounds.md).
- **For the negative result in full** — 003 through 017 in order.

## Index

- [001 — Win-probability model family](001-winprob-model-family.md)
- [002 — Maia's rating-shift proxy for time pressure](002-maia-clock-proxy.md)
- [003 — Practical scoring does not beat engine ranking at Plan 002 defaults](003-practical-scoring-gate.md)
- [004 — Widening the reply support does not make traps representable](004-trap-support-not-the-cause.md)
- [005 — Probability-weighted trap metrics](005-probability-weighted-trap-metric.md)
- [006 — Fitted temperature, unflattened clock axis, first Test 0](006-fitted-temperature-and-calibration.md)
- [007 — Severity-matched controls](007-severity-matched-controls.md)
- [008 — Gate re-run fails on a sound instrument](008-gate-rerun-fair-test.md)
- [009 — The scramble AUC is a position-level signal](009-score-decomposition.md)
- [010 — No temperature buys ranking headroom; move-level objective dead at depth 1](010-move-level-objective-dead.md)
- [011 — The position-level signal is mostly clock advantage](011-position-signal-is-mostly-clock.md)
- [012 — The position-level signal is AUC 0.589, measured without confounds](012-clean-effect-size.md)
- [013 — Two-move traps are common, and 85% sit outside Stockfish's top five](013-two-move-traps-exist-outside-top-five.md)
- [014 — Depth 2 works; the opponent model cannot represent the tempting move](014-opponent-support-excludes-the-tempting-move.md)
- [015 — Maia gives the bait real mass, but only in a fifth of positions](015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md)
- [016 — The bait-mass lift is engine rank in disguise](016-bait-mass-lift-is-engine-rank-in-disguise.md)
- [017 — The move-level objective is closed: the divergent region is empty](017-move-level-objective-closed.md)
- [018 — Curve features v2: scramble clock, mate, rating curvature, and a no-inversion constraint](018-curve-features-v2.md)
- [019 — Maia policy entropy carries no outcome signal; narrowness is not time trouble](019-maia-entropy-carries-no-outcome-signal.md)
- [020 — Fitted narrowness adds no measurable outcome accuracy](020-fitted-narrowness-adds-no-outcome-accuracy.md)
- [021 — Mating-material bounds constrain rules-impossible scores](021-mating-material-bounds.md)
- [022 — The fitting rows carried the eval after the move being played](022-eval-alignment-defect.md) *(proposed)*
- [023 — A one-move human look-ahead adds no outcome accuracy](023-one-move-human-lookahead-adds-nothing.md) *(proposed)*
- [024 — The divergence flag read Maia's rank, not Stockfish's](024-divergence-flag-read-maia-not-stockfish.md)
- [025 — Curves are fitted on the Stockfish 16 eval scale](025-curves-fit-on-the-stockfish-16-eval-scale.md)
- [026 — Curve v4: gradient-boosted trees on the game so far](026-curve-v4-gradient-boosted-trees-on-game-history.md) *(proposed)*

## Instrument defects, recorded

Seven defects produced confident wrong numbers before being caught: ADR 002's argmax,
003's severity leak, 004's reply support, 013's first probe, Plan 010's median
criterion, 016's `score_margin`, and 024's divergence rank, which read Maia's rank of
the bait as Stockfish's and underlies 016's confound and 017's closure. Two
research-level results also shrank under baseline checks — 011's 0.820 → 0.589 and
016's 4.53× → confounded. ADR 024 shows the second was the rank defect, not a
confound. Two more defects changed no recorded number: lc0 keyed castling as
king-takes-rook, and lc0 carried search state between positions (024). They are
listed because a record that hides its own errors cannot be used to judge its
conclusions.

ADR 026 adds an input defect. chess.com publishes post-game ratings, which carry
the result. A chess.com-aware model scored 0.524 on held-out players against 0.553
for the plain model, and lost the gain entirely once given pre-game ratings. The
same leak had reached every chess.com review in the app under every curve.
