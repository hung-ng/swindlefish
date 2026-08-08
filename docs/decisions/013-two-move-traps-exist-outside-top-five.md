# 013 — Two-move traps are common, and 85% sit outside Stockfish's top five

**Date:** 2026-08-02
**Status:** accepted
**Reopens the scope of:** [ADR 010](010-move-level-objective-dead.md) — which closed
the move-level objective *at depth 1 over top-5 candidates*, a scope now shown to be
load-bearing

## Context

ADR 010's conclusion was deliberately scoped. Two assumptions inside it were never
tested:

- **Depth 1 cannot represent a two-move trap.** The scorer evaluates the position
  immediately after the opponent's reply, but a swindle is usually "I play this, they
  take, *then* the tactic appears" — one ply beyond the horizon.
- **Candidate width was fixed at five.** Reply width was widened to 20
  ([ADR 004](004-trap-support-not-the-cause.md)); our own candidate set never was.

`data/candidate_coverage.json` appeared to settle the second question: 80.5% of played
escape moves were already in Stockfish's top five, 98.5% in the top twenty. That table
was read as "widening will not help."

**It could not answer the question.** Coverage measures moves humans *played and won
with* — necessarily moves humans **found**. It is blind to traps nobody located. A
strong trap that no player in 12.7M games discovered contributes nothing to it. The
measurement is conditioned on human discovery, so it can say "widening will not
recover the moves humans found" and nothing more.

Plan 008 pre-registered a probe that searches
with an engine instead of harvesting from game results, precisely to correct that
blindness. It gates a ~100× compute decision, so it was designed to be cheap.

## Correction made during implementation, and why it matters

The first version modelled the opponent's reply as **Stockfish's best move**, on the
reasoning that a trap surviving a perfect opponent is the strict test.

**That was wrong in exactly the way ADR 004 was wrong.** A perfect opponent never
falls for a trap, so the payoff condition was unreachable by construction. Measured
over 364 apparent-blunder candidates: best payoff **+44cp** against a +100cp bar,
median **−285cp**. Zero traps were findable in any position, whatever the data
contained.

That version would have reported *"two-move traps are rare — stop, ADR 010
generalises"*: the exact opposite of the truth, from an instrument that could never
have found one.

**What caught it** was testing the probe against Legall's Mate, a trap known to exist.
It returned zero, and the null was traced rather than trusted. The reply model is now
the **highest-value capture available**, falling back to the engine's best when
nothing can be taken — a trap is defined by the *natural* move losing, and material is
what club players reach for. Re-validated on Legall's Mate: the natural reply after
`Nxe5` is now `Bxd1`, grabbing the queen, after which White has forced mate. The old
model chose `dxe5`, declining, and saw nothing.

## The measurement

800 primary-regime positions, top-20 candidates, depth 12. A trap looks ≥100cp worse
now and leaves us ≥100cp better after the natural reply.

| | |
|---|---:|
| positions scanned | 800 |
| with a real choice (≥5 legal moves) | 586 (73.2%) |
| **positions containing a trap** | **247 (42.2%)** |
| traps found | 1,184 |
| **outside Stockfish's top five** | **1,011 (85.4%)** |
| traps that are forced mate | 0 |

Rank distribution, as a share of all traps found:

| rank | 2–5 | 6–10 | 11–15 | 16–20 |
|---|---:|---:|---:|---:|
| share | 14.6% | 25.4% | 29.4% | 30.6% |

**The distribution is flat, not decaying.** There are more traps at rank 16 (79) than
at rank 5 (49). Traps are spread evenly across the candidate list rather than
concentrated near the top, which is the signature of a population that candidate
width — not depth alone — was hiding.

**Quality of the trap population, stated so the headline is not over-read.** The
median trap position has 31 legal moves, so these are mostly genuine choices rather
than near-forced sequences. But **26.2% of the 1,184 records have `apparent_cp` at or
below −9000**, meaning the candidate already scores as forced-mate-against, where
"looks like a blunder" is not a meaningful description. Restricting to positions with
≥8 legal moves and a non-mate candidate evaluation leaves **838 records over 215
unique positions**, 736 of them ranked outside the top five. That stricter subset is
the honest basis for downstream work, and it is still large.

Both pre-registered conditions clear, and not narrowly: 42.2% against a 10% floor,
85.4% against a 33% bar.

## Decision

**Depth-2 expectimax at multipv 20 is justified.** Plan 008's "GO, WIDE" branch is the
one that occurred, and it was written before measurement.

**ADR 010 is not overturned; its scope is reopened.** Its finding — that practical
scoring does not beat engine ranking *at depth 1 over top-5 candidates* — stands
exactly as measured. This ADR shows that scope was doing real work: a large population
of traps is structurally invisible to that configuration. Whether scoring them
produces *better move rankings* is untested and is what a depth-2 gate re-run would
decide.

**The coverage-based argument against widening is retired.** It answered a different
question than the one it was being used for.

## Alternatives considered

- **Read 42.2% prevalence as already justifying a product.** Rejected. Existence of
  traps is not evidence that a scorer ranks them correctly, and every prior headline
  in this project shrank under scrutiny (ADRs 009, 011, 012). The gate is the test.
- **Trust the first probe's zero result.** Rejected on evidence — and this is the
  fourth instrument defect of this shape in the project (ADR 002's argmax, ADR 003's
  severity leak, ADR 004's reply support, ADR 011's clock confound). Testing a null
  against a known-positive case cost minutes.
- **Go narrow (multipv 5) to save compute.** Rejected by the data: 85.4% of traps sit
  outside the top five, so a narrow depth-2 run would miss most of what it is being
  built to find.
- **Use a softmax reply distribution rather than the top capture.** Deferred, not
  rejected. The probe asks a structural existence question and the biggest-capture
  heuristic is legible and cheap; the full opponent model belongs in the scorer, where
  it is already calibrated (ADR 006).

## Consequences

**Established:** two-move traps exist in 42.2% of losing positions offering a real
choice, and 85.4% of them are outside the candidate set every measurement in this
project has used. The negative results from ADRs 008 and 010 were produced by a
configuration that could not see them.

**Cost implication:** depth 2 is roughly 100× the leaf evaluations of depth 1, and
multipv 20 a further 4×. The full 800-position gate is not affordable at that scaling;
a depth-2 run must reduce position count first, exactly as
Plan 003 reduced rather than narrowing width.

**Caveat carried forward:** none of the 1,184 traps is a forced mate. They are
evaluation swings, so whether a club player actually walks into them depends on the
opponent model — which is calibrated but known to be overconfident by ~17pp at the top
of its range (ADR 006).

**Next evidence needed:** depth-2 expectimax at multipv 20 on a reduced sample, then
the unchanged §7 gate. Thresholds do not move.
