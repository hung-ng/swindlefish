# 016 — The bait-mass lift is engine rank in disguise

> Under review: the "Stockfish rank" used below was Maia's own rank. See [ADR 024](024-divergence-flag-read-maia-not-stockfish.md).

**Date:** 2026-08-03
**Status:** under review (see ADR 024)
**Scopes:** [ADR 015](015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md) — Maia's
bimodal bait mass is real, but it is not independent of what Stockfish already ranks
**Does not close:** the move-level objective. The confound leaves the underlying question
unanswered rather than answered negatively.

## Context

[ADR 015](015-maia-gives-the-bait-mass-in-a-fifth-of-positions.md) found Maia's weight on
the trap-springing reply to be bimodal: at or above the measured 2.3% human severe-bait
rate in 24/120 positions, near zero in the rest.
Plan 011 was pre-registered to ask the sharpened
question that follows — *in the positions where the opponent model genuinely expects the
bait to be taken, does the practical scorer rank the trap?* — by stratifying on bait mass
rather than filtering, because the pool holds only 188 unique FENs.

The plan's pre-registered primary criterion: at depth 2, the trap's top-3 rate in the
high-mass stratum is **≥ 3×** the low-mass stratum at **Fisher exact p < 0.05**. A power
table was computed before measuring — the check ADR 015 recorded Plan 010 as lacking —
establishing that a 3× lift was detectable and a 1.5× lift was not.

## What was measured

**Phase 1.** `load_positions` was extracted to [`trap_positions.py`](../../research/scripts/move_selection/trap_positions.py) and
`trap_weight_diagnostic.py` gained `--probe/--limit/--all-ranks`, so bait weights can be
produced without a prior scoring run. The probe route reproduces ADR 015
**bit-identically** on the overlapping 120 positions (same keys, every weight equal).
Over the full pool: **32/188 (17.0%) high-mass**, above the plan's ≥25 falsification
threshold, median weight 0.1355 within that stratum. ADR 015 predicted ~37.

**Phase 2.** All 188 positions scored under Maia at depth 1 and depth 2, multipv 20.

**Phase 3, the pre-registered comparison:**

| depth | high-mass | low-mass | lift | Fisher exact *p* |
|---|---:|---:|---:|---:|
| depth 1 | 14/32 (43.8%) | 17/156 (10.9%) | 4.01× | <0.0001 |
| **depth 2** | **13/32 (40.6%)** | **14/156 (9.0%)** | **4.53×** | **<0.0001** |

**The primary criterion passes.** 4.53× against a 3× bar, far past the p<0.05 threshold.

**The secondary criterion fails.** Within the high-mass stratum, depth 2 against depth 1
gives 1 vs 2 discordant pairs, McNemar exact *p* = 1.0. Across the whole pool depth 2 is
*worse* than depth 1: 27/188 against 31/188, a margin of **−2.1pp**. There is no depth
dependence anywhere in this result.

Plan 011 §6 pre-registered that combination as **"ranking lift without depth dependence —
mechanism unclear; ADR records the anomaly, diagnose before any gate run."**

## The diagnosis: a free feature explains it better

Non-negotiable #4 requires checking any positive result against trivial baselines
(ADR 011: a headline AUC of 0.820 turned out to be 0.808 attributable to subtracting two
clock readings). Stratifying instead on **the bait's rank in Stockfish's own reply list**:

| stratifier | high stratum | low stratum | Fisher exact *p* |
|---|---:|---:|---:|
| Maia bait mass ≥ 0.023 | 13/32 (40.6%) | 14/156 (9.0%) | <0.0001 |
| **bait in Stockfish's top 3** | **13/26 (50.0%)** | **14/162 (8.6%)** | **0.000002** |

The free feature separates the outcome *more strongly* than the policy network does. And
the two stratifiers are nearly the same partition:

| | |
|---|---:|
| Maia high-mass positions | 32 |
| positions where the bait is Stockfish-top-3 | 26 |
| overlap | **26 (81% of high-mass)** |

Median rank of the bait inside Stockfish's reply list is **2** in the high-mass stratum
against **13** in the low-mass one.

So "Maia puts mass on the bait" is, in this sample, largely a restatement of "Stockfish
also rates the bait highly". Where the two coincide, the reply is not really *bait* in
ADR 013's sense — the trap works on the premise that the tempting reply is objectively
bad, and a reply the engine ranks second is not that. The stratification was intended to
isolate positions where the human model diverges from the engine; it instead isolated
positions where they agree.

**This does not retract ADR 015.** Maia's bait mass is bimodal and `StockfishNoise` never
reaches 0.023 in a single position at any temperature. That finding stands. What ADR 016
adds is that the high-mass mode is not the *independent* signal it was taken for.

## An instrument defect, recorded

`depth2_sanity.py`'s per-position economics diagnostic — added under Plan 010's review —
computed `score_margin` as the trap's score minus `ranked[0]`'s, the top-ranked move.
Whenever the trap wins, `ranked[0]` *is* the trap, so the margin is ≤ 0 by construction
and the reported "trap outscores every alternative: 0/188 (0.0%)" could only ever have
been zero.

Fixed to compare against the best alternative excluding the trap itself. The corrected
quantity is equivalent to *the trap ranking first*, which the stored ranks already carry:
**8/188 (4.3%) overall, 6/32 within the high-mass stratum**. No re-run was required.

**No pre-registered criterion read this field** — the primary and secondary both read
`depth2_rank`, produced by `rank_moves` and untouched by the defect — so the Phase 3
result is unaffected. Recorded because a wrong number reached an artifact on disk, and
because it is the sixth instrument defect in this project's history (ADR 002's argmax,
003's severity leak, 004's reply support, 013's first probe, Plan 010's median criterion,
and this).

## Decision

**The Plan 011 primary criterion passed and the result is not claimed as a pass.** It is
recorded as confounded: a free feature available without any opponent model produces a
larger, more significant separation on the same data, and it partitions the sample almost
identically (81% overlap).

**The move-level objective is NOT closed.** Plan 011's closure row required the primary
to fail with a lift below 1.5× — a calibrated-where-it-matters model, given a favourable
sample, failing to rank traps. That is not what happened. The measurement neither
vindicates the objective nor condemns it; it establishes that this stratifier cannot
distinguish the two.

**No §7 gate run.** Plan 011 §6 requires diagnosis before any gate work when the secondary
fails, and the diagnosis above says the stratifier is confounded. A gate run under Maia
would inherit the confound.

**Depth 2 remains not the constraint, and is now mildly contraindicated.** −2.1pp across
the pool and McNemar *p* = 1.0 within the high-mass stratum. Nothing in three plans has
shown depth 2 beating depth 1 on any sample. `DEFAULT_SEARCH_DEPTH` stays 1.

## Alternatives considered

- **Report the 4.53× lift as a pass and proceed to the gate.** Rejected. It was
  pre-registered as a pass *conditional on the secondary*, which failed, and the baseline
  check — mandatory under non-negotiable #4 — shows a free feature doing the work. Every
  headline in this project that skipped that check shrank later.
- **Retract ADR 015.** Rejected. The bimodality is real and reproduces bit-identically.
  Only the interpretation of the high mode changes.
- **Re-run Phase 3 stratifying on Maia mass residualised against engine rank.** Deferred,
  not rejected — this is the right next measurement, but only **6** positions have high
  Maia mass with the bait outside Stockfish's top 3, so the contrast is unmeasurable on
  this pool. It needs a wider probe run, which is its own plan with its own power
  calculation.
- **Close the move-level objective.** Rejected. Closure requires the model to be given a
  fair chance and still fail. The confound means it was never given one here.
- **Move to Maia-2/Maia-3.** Deferred. The problem exposed is that the stratifier does not
  isolate model-specific belief, and a better model does not fix a confounded contrast.

## Consequences

**Established:** in the ADR 013 trap population, Maia's high bait mass and Stockfish's own
preference for the bait coincide 81% of the time. Any future analysis stratifying on
opponent-model belief over this population must residualise against engine rank or it
measures the engine.

**Established:** depth 2 does not beat depth 1 under any opponent model tested —
`StockfishNoise` (+2.5pp, *p*=0.51, ADR 014) or Maia (−2.1pp, *p*=1.0, here).

**Established:** the plan's own §7 caveat was the operative one. It warned that the
stratification variable and the scorer share Maia, so a pass would describe Maia's
self-consistency rather than a model-free fact. The measurement confirmed it, which is an
argument for writing such caveats down before measuring.

**Open, and now needing a new sample:** whether opponent-model belief *independent of
engine rank* predicts trap rankability. Answering it requires trap positions where the
bait is engine-unattractive but human-attractive — 6 exist in the current pool. A probe
run selecting for that divergence is the next plan, and it should compute its power before
it is paid for.

**Artifacts:** `data/trap_weight_diagnostic_maia_188.json` (bait weights, both views) and
`data/depth2_sanity_maia_188.json` (depth-1 and depth-2 ranks, economics fields — with
`score_margin` computed by the defective definition described above; use `depth2_rank == 1`
instead). [`trap_positions.py`](../../research/scripts/move_selection/trap_positions.py) now holds the shared filter, with
[`test_trap_positions.py`](../../research/tests/move_selection/test_trap_positions.py) asserting the prefix property that makes the 120 a valid
subset of the 188.
