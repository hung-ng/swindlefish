# 003 — Practical scoring does not beat engine ranking at Plan 002 defaults

**Date:** 2026-08-01
**Status:** superseded by [008](008-gate-rerun-fair-test.md) — same verdict, reached
on a sound instrument. The caveats recorded below (unmatched controls, uncalibrated
reply model) were all closed, and the gate still fails.

## Context

Plan 002 implemented depth-1 expected-score ranking over Stockfish's top five
candidates and a clock/rating-conditioned `StockfishNoise` reply model. The primary
gate was pre-registered before results were inspected:

- the played escape move must appear in swindlefish's top three at least 15
  percentage points more often than in Stockfish's top three; and
- practical score must separate escapes from controls at AUC at least 0.60, while
  Stockfish evaluation remains near 0.5.

The safety and instrumentation checks passed. Practical scoring stayed within 100cp
of Stockfish in four balanced-position tests. The played escape move appeared in
Stockfish's top five in 80.5% of 200 cases, so candidate width did not dominate the
measurement.

The primary gate used 406 comfortable-clock positions (189 escapes, 217 controls):

| Metric | Result | Required |
|---|---:|---:|
| Stockfish top-3 rate | 74.1% | — |
| swindlefish top-3 rate | 78.8% | — |
| top-3 margin | **+4.8pp** | **≥+15pp** |
| practical-score AUC | 0.650 | ≥0.600 |
| delta-uplift AUC | 0.575 | — |
| Stockfish-eval AUC | 0.639 | ≈0.500 |

The primary gate therefore failed. The AUC comparison also exposed a sampling
limitation: the implementation produced equal-sized controls but did not match them
to escapes by evaluation severity, so Stockfish evaluation itself separates the two
groups. Practical score improves that AUC by only 0.011. This caveat does not affect
the independent top-3 failure.

The exploratory scramble run streamed 1,008,846 games to obtain 400 escapes and 400
controls under 10% remaining time-resource:

| Metric | Result |
|---|---:|
| Stockfish top-3 rate | 64.8% |
| swindlefish top-3 rate | 65.8% |
| top-3 margin | **+1.0pp** |
| practical-score AUC | 0.848 |
| delta-uplift AUC | 0.497 |
| Stockfish-eval AUC | 0.541 |

Practical score predicts which scramble positions become escapes, but delta has no
separating power and the move ranking remains essentially Stockfish's ranking.

## Decision

**Do not proceed to a user-facing Plan 003 on the current scorer.** Keep the engine,
cache, opponent-model, scoring, and validation layers as a research foundation, but
do not claim that practical scoring beats engine ranking.

Any continuation must be a new measurement cycle, not a threshold adjustment. It
must first match controls by evaluation severity and calibrate the reply model on
held-out human moves. Only then is a rerun of the same +15pp/0.60 gate informative.

## Alternatives considered

- **Declare success from practical-score AUC alone.** Rejected. Stockfish eval also
  separates the primary groups, and the actual move-ranking margin misses by more
  than ten percentage points.
- **Treat the scramble AUC of 0.848 as success.** Rejected. Delta AUC is 0.497 and
  top-3 uplift is only +1.0pp, so the absolute score predicts outcomes without
  identifying better practical moves.
- **Lower the +15pp threshold after seeing +4.8pp.** Rejected. Moving a
  pre-registered threshold after observing results would make the gate meaningless.
- **Widen candidates immediately.** Rejected as the primary explanation: top-five
  coverage already passed at 80.5%, and top-ten would increase compute while leaving
  the reply model and ranking objective unchanged.

## Consequences

**Retained value:** a shared restartable UCI layer, persistent search cache,
mate-aware Stockfish wrapper, swappable opponent protocol, tested depth-1 scorer,
leakage-free sampler, and reproducible validation tools.

**Blocked:** a user-facing analysis product and any claim that delta identifies
better human-facing moves.

**Next evidence needed:** evaluation-severity-matched controls, held-out calibration
for the reply distribution, and an analysis of why practical score changes so few
top-three rankings even where its absolute score predicts escape outcomes.
