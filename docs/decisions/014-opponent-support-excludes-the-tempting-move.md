# 014 — Depth 2 works; the opponent model cannot represent the tempting move

**Date:** 2026-08-02
**Status:** accepted
**Scopes:** [ADR 013](013-two-move-traps-exist-outside-top-five.md) — its traps are
real, but the scorer never gets a chance to value them
**Does not close:** the move-level objective. It has still never been fairly tested.

## Context

[ADR 013](013-two-move-traps-exist-outside-top-five.md) established that two-move traps
exist in 42.2% of losing positions offering a real choice, and that 85.4% sit outside
Stockfish's top five. Plan 009 was pre-registered
to act on that: build depth-2 expectimax at multipv 20, then re-run the unchanged §7
gate.

Phase 1 built it. Phase 2 was the pre-registered falsification point — score positions
*known* to contain a trap at depth 1 and depth 2, and check that depth 2 finds the trap
move more often. If depth 2 cannot beat depth 1 on a deliberately favourable sample, it
will not beat it on a random one.

## What was measured

Depth-2 expectimax is implemented and correct (`scoring.py`, `search_depth` parameter;
depth 1 preserved and still tested). Validated on a hand-built trap and on Legall's
Mate.

**Phase 2, on positions selected for containing a trap** — filtered per ADR 013's own
caveat to `legal_moves >= 8`, `apparent_cp > -9000`, `rank > 5`:

| | n=30 | n=120 |
|---|---:|---:|
| trap move in top 3, depth 1 | 1/30 (3.3%) | 5/120 (4.2%) |
| trap move in top 3, depth 2 | 4/30 (13.3%) | 8/120 (6.7%) |
| margin | +10.0pp | **+2.5pp** |
| mean rank of the trap | 9.7 → 10.0 | 11.07 → 11.29 |
| McNemar exact *p* | 0.25 (the floor at that n) | **0.51** |
| sign test, rank movement | 0.85 | **0.92** |

The n=30 margin was 3 discordant positions against 0, at a sample size where McNemar
*cannot* produce a *p* below 0.25 regardless of outcome. Widening to 120 — cheap,
using 188 filtered positions ADR 013 had already left on disk — collapsed it to
+2.5pp. Rank movement is a coin flip: 50 improved, 52 worsened, 18 unchanged.

**Phase 2 fails.** Under Plan 009 §7 that reads "ADR, stop; the move-level objective is
closed across depths 1–2 and widths 5–20."

## Why that reading would have been wrong

The §7 row assumes the depth-2 test was *fair*. It was not, and the reason is
mechanical.

For each of the 120 positions, the probability the opponent model assigns to the reply
that springs the trap:

| | |
|---|---:|
| positions | 120 |
| mean weight on the trap-springing reply | **0.0000** |
| starved (< 0.05) | **120/120 (100%)** |
| reply absent from the model's support entirely | 91/120 (75.8%) |

The payoff line is multiplied by ~1e-8 before it reaches the expected score. A trap
worth a full point contributes nothing. Depth 2 was searching correctly against an
opponent model that had already discarded the relevant reply.

**Temperature is not the fix.** The obvious next move — flatten the softmax so the
tempting reply gets weight — was tested before it was paid for:

| `base_cp` | trap-reply weight (mean) | median | top-reply share | starved |
|---:|---:|---:|---:|---:|
| 20.0 *(fitted, ADR 006)* | 0.0000 | 0.0000 | 0.746 | 100% |
| 100.0 | 0.0013 | 0.0000 | 0.291 | 100% |
| 300.0 | 0.0065 | 0.0000 | 0.148 | 95% |
| 600.0 | 0.0082 | 0.0000 | 0.119 | 92% |
| 1200.0 | 0.0090 | **0.0000** | 0.107 | 92% |

At `base_cp` 1200 the distribution is essentially uniform over the support, and the
median weight is *still exactly zero*. Flattening cannot give probability to a move
that was never in the set.

**The cause is the support, not the weighting.** `StockfishNoise.replies()` builds its
distribution from `engine.candidates(multipv=top_k)` — Stockfish's top 20, ranked by
*objective quality*. These positions average **44 legal replies**, and in **80%** of
them the trap-springing reply falls outside that top 20.

A trap works precisely because the tempting move is objectively bad. Ranking the
opponent's options by engine quality and truncating therefore removes the tempting move
by construction — the more effective the bait, the more certainly it is filtered out.
`trap_probe.py` models the natural reply as the highest-value capture (ADR 013), which
is exactly the kind of move engine ranking discards.

**This is the fourth instance of this failure shape**, after ADR 002's argmax, ADR 003's
severity leak, and ADR 004's reply support. Each time an instrument was structurally
unable to observe the phenomenon and returned a confident null. ADR 004 is the near-exact
precedent: a perfect opponent never falls for a trap. Widening *k* was tried there and
did not help — this ADR identifies why. The problem was never the width of the ranking;
it is that the ranking is by the wrong quantity.

## Decision

**Depth-2 expectimax is kept.** It is implemented, tested, and not the constraint.
Depth 1 remains the default (`DEFAULT_SEARCH_DEPTH = 1`) until there is a reason to pay
for depth 2.

**Phase 3 is not run.** The §7 gate at depth 2 would test the same starved opponent
model on a harder sample. Hours of compute to fail a test whose failure mechanism is
already known and measured is not a question worth asking.

**The move-level objective is NOT closed.** Plan 009 §7's closure row is declined on the
grounds that its precondition — a fair depth-2 test — did not hold. Six plans have now
eliminated narrow reply support (ADR 004), a probability-blind trap metric (005),
hand-set temperature (006), unmatched controls (007), reply-model sharpness (010), and
now search depth and candidate width. What remains untested is whether the objective
works against an opponent model that can represent a tempting move at all.

**The next variable is the opponent model's support**, and it is genuinely identified
rather than guessed: the model needs to include tempting-but-bad moves — captures and
checks — regardless of engine rank, with temperature applied over that set. That is a
change to `opponent.py`, not a parameter sweep, and it gets its own pre-registered plan
rather than being appended to Plan 009 after seeing these results.

## Alternatives considered

- **Read +2.5pp as a pass and run the gate.** Rejected. *p* = 0.51, and the rank
  movement is a coin flip. Every prior headline in this project shrank under scrutiny.
- **Accept the n=30 +10pp result.** Rejected on power: 3-vs-0 discordant pairs cannot
  clear *p* = 0.25. Widening the sample cost minutes and reversed the reading.
- **Close the move-level objective per §7.** Rejected on the evidence above. Recording a
  pre-registered outcome matters, but so does noticing when its precondition failed —
  and the diagnostic that established this was run before, not after, the conclusion was
  drafted.
- **Raise the temperature and re-run Phase 2.** Rejected by measurement, and this was the
  originally recommended next step. The sweep above showed a median weight of zero at
  60× the fitted temperature, so the ~25-minute re-run would have measured nothing.
- **Swap in `MaiaOpponent`.** Deferred, per Plan 009 §9 and ADR 010's finding that better
  human *prediction* worsened the ranking. Maia ranks by human likelihood, which may have
  the same defect in a different coordinate; that is a question for the new plan.

## Consequences

**Established:** depth-2 search and multipv-20 width are not the binding constraint. The
opponent model's support is. In 80% of trap positions the move that makes the swindle
work is not among the replies the model considers, at any temperature.

**ADR 006's ~17pp overconfidence understates the problem in this regime.** It measured
calibration over moves humans played; this measures a tail that is empty rather than
merely mis-weighted.

**ADR 013 is unaffected.** Its traps were found by engine search, not by the scorer, and
nothing here bears on their existence.

**Carried forward:** `data/depth2_sanity_120.json` and `data/trap_weight_diagnostic.json`
hold the per-position records, so the next plan can re-score exactly these positions and
compare directly rather than re-measuring.

**Next evidence needed:** an opponent model whose support contains the tempting move,
then Phase 2 re-run on the same 120 positions. If traps rank there, the objective works
and this was always a support defect. If they still do not, the objective is dead and
the closure is earned.
