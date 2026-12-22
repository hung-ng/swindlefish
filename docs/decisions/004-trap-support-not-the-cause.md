# 004 — Widening the opponent's reply support does not make traps representable

**Date:** 2026-08-01
**Status:** accepted

## Context

Plan 003 opened with a structural diagnosis of
why [ADR 003](003-practical-scoring-gate.md)'s gate failed. `opponent.py` built the
reply distribution from `engine.candidates(board, multipv=top_k)` with `top_k = 5`,
so all probability mass sat on near-best engine replies. Since a swindle is a move
whose *natural human reply loses*, and a losing move is not in Stockfish's top five,
the argument was that `P(opponent falls for it) = 0` by construction and `trap_value`
therefore could not be large when a trap existed.

That diagnosis predicted a specific, cheap-to-test consequence: widening the reply
support should make `trap_value` materially nonzero on known escapes. Plan 003 made
that prediction its Phase 1 falsification point and pre-committed to stopping if it
failed.

**Method.** [`trap_support.py`](../../research/scripts/move_selection/trap_support.py) on 50 known escape positions from
`data/swindles.parquet`, depth 12, candidate multipv 5. For each position it takes
the maximum `trap_value` over the candidate moves — the question is whether *some*
move is a representable trap — at reply width 5 and at reply width 20.

## The measurement

| reply width | n | mean | median | p90 | max | ≥0.05 |
|---|---:|---:|---:|---:|---:|---:|
| narrow (5) | 50 | 0.0105 | 0.0055 | 0.0255 | 0.0609 | 2.0% |
| wide (20) | 50 | 0.0104 | 0.0066 | 0.0244 | 0.0427 | 0.0% |

Widening raised `trap_value` in only 36% of positions, and the distribution is
unchanged in mean. **Phase 1 fails.**

The widening itself worked, which is what makes the null result trustworthy. Direct
inspection of the reply distributions confirms the support genuinely changed: at
width 20 the sets hold up to 20 replies, the top reply's probability falls (0.80 →
0.22 in one case, 0.25 → 0.11 in another), and up to 68% of probability mass sits on
replies that were absent at width 5. The instrument moved; the metric did not.

**Why.** `trap_value` (`scoring.py:160`) is
`scores_by_reply[most_likely] − scores_by_reply[best_for_opponent]` — a difference
between two *leaf scores*. It is blind to how much probability the losing reply
carries. Widening the support adds losing replies but gives each of them small
probability, which changes the difference hardly at all while diluting the
`most_likely` anchor. A metric that ignores `P(blunder)` cannot grow when a blunder
becomes representable. The support was never the binding constraint.

## Decision

**Reject the reply-support diagnosis, and stop Plan 003 before Phases 2–4.** The
plan's own falsification condition was met and is honoured rather than
reinterpreted. Phases 2–4 — fitting `T`, calibration, and the ~13h gate re-run —
are not run, because they were all premised on Phase 1 passing.

**Keep the widened default.** `DEFAULT_TOP_K` stays at 20. It is a more faithful
model of a human reply distribution regardless of this result, and the compute cost
is only paid by runs that ask for it.

**ADR 003 is not superseded.** Plan 003 anticipated superseding it with the finding
that the objective was "untested rather than broken". That rewrite is not warranted:
the structural cause it would have asserted is the one measured false here. ADR 003's
conclusion — practical scoring does not beat engine ranking at these defaults — still
stands on its own evidence.

## Alternatives considered

- **Widen further, to 40 or to all legal moves.** Rejected. The failure is in the
  metric's definition, not the width; the 5→20 step already added most of the
  reachable probability mass and moved the mean by −0.0001. More width buys the same
  blindness at four times the compute.
- **Proceed to Phases 2–4 anyway, since the widened support is more realistic.**
  Rejected. This is precisely what the pre-registered falsification point exists to
  prevent, and it would spend ~13h to test a hypothesis whose stated mechanism has
  already been measured false.
- **Redefine `trap_value` now and re-run Phase 1.** Rejected *as part of this ADR*,
  though it is the most promising next step. Changing the metric after seeing the
  result requires its own pre-registration, not an inline patch to a failed phase.
- **Treat the 36% of positions that improved as partial support.** Rejected. The
  mean is flat and the material fraction went *down*, from 2.0% to 0.0%. A
  sign-only improvement with no magnitude is what noise looks like.

## Consequences

**Established:** the cause of ADR 003's failure is not the opponent's reply support.
The remaining candidates named by Plan 003 are `scoring.py`'s objective and the
win-probability curve — and this ADR adds a third, more specific one: `trap_value`
is probability-blind and cannot serve as a trap detector in its current form.

**Retained:** a wider, more realistic reply distribution, and
[`trap_support.py`](../../research/scripts/move_selection/trap_support.py) as a cheap re-runnable probe for any future change to the
metric or the opponent model.

**Still open, and untouched by this result:** the two debts ADR 003 recorded remain
unpaid, because the phases that would have paid them did not run — `T` is still
hand-set rather than fitted, reply calibration (Test 0) is still unmeasured, and
controls are still not severity-matched.

**Next evidence needed:** a `trap_value` that weights the losing reply by its
probability — something closer to `Σ P(reply) · (our_score(reply) − best_case)` —
pre-registered and tested against the same Phase 1 probe before any further gate run.
ChessMimic remains gated behind a working trap metric, not ahead of it.
