# 024 — The divergence flag read Maia's rank, not Stockfish's

**Date:** 2026-12-11
**Status:** accepted
**Puts under review:** [ADR 016](016-bait-mass-lift-is-engine-rank-in-disguise.md) and
[ADR 017](017-move-level-objective-closed.md). Both used a rank they called
Stockfish's that was Maia's own.

## Context

`research/scripts/trap_weight_diagnostic.py` at commit `6cc30d2`, line 189, set the
rank behind Plan 012's divergence flag:

```python
engine_rank = measured["truncated"]["reply_rank"]
```

`reply_rank` is the bait's place in the current opponent's top-20 reply distribution.
Under `--opponent maia` that is Maia's rank of the bait. ADR 016 reported it as "the
bait's rank in Stockfish's own reply list", and ADR 017 used it as "engine rank of
bait" in its divergence definition and both of its tables.

The defect surfaced on 2026-12-11 while the Maia trap diagnostic was being re-run
after the castling fix below. The re-run computed Stockfish 19's rank of the same
bait, every legal reply ranked at depth 12, and the numbers did not match the ADRs.
To confirm the mechanism, ADR 016's and ADR 017's stated numbers were recomputed from
the August file's `truncated.reply_rank`. They reproduce exactly: 26 positions in the
"top 3", 26 of them high-mass, medians 2 and 13, 13/26 against 14/162. ADR 017's six
divergent rows carry "engine ranks" 6, 4, 5, 6, 4 and 5. Those are Maia's ranks.
Stockfish 19 ranks the same six baits 42, 12, 40, 29, 4 and 35.

Read as Maia's rank, the August findings are close to tautologies. A bait with at
least 0.023 of Maia's mass usually sits in Maia's own top 3, so "high mass and bait
in the top 3" coincided 81% of the time, and "high mass but rank above 3" was rare
by construction.

## Corrected numbers

The pool is the same 188 trap positions, the same baits and the same Maia weights.
Stockfish 19 ranks come from `data/trap_weight_diagnostic_maia_188_adr024.json`
(depth 12, every legal reply). Stockfish 18 ranks come from the August
`data/eval_cache.sqlite`, where 130 of the 188 post-trap positions have a depth-12
search: 120 at full width and 10 at top 20. The other 58 have no Stockfish 18 row and
are left out of that column. Depth-1 and depth-2 trap ranks are the stored August
ones in `data/depth2_sanity_maia_188.json`.

**ADR 016, the baseline stratifier.**

| quantity | stated | Stockfish 19, 188 | Stockfish 18, 130 covered |
|---|---:|---:|---:|
| positions with the bait in the top 3 | 26 | 3 | 2 |
| high-mass positions among them | 26/32 (81%) | 2/32 (6%) | 1/24 (4%) |
| median bait rank, high vs low mass | 2 vs 13 | 12 vs 35 | 15 vs 36 |
| depth-2 top-3 rate, bait top 3 vs not | 13/26 vs 14/162 | 3/3 vs 24/185 | 1/2 vs 19/128 |
| Fisher exact *p* | 0.000002 | 0.003 | 0.29 |

The Maia-mass stratifier itself is untouched: 13/32 against 14/156, *p* = 0.00004.
The Stockfish 18 medians exclude 9 low-mass baits that fell outside a stored top-20
list.

**ADR 017, the divergent region.** Divergent means Maia weight at least 0.023 and the
bait above the rank cut.

| quantity | stated | Stockfish 19, 188 | Stockfish 18, 130 covered |
|---|---:|---:|---:|
| divergent at cut > 3 (pre-registered) | 6 | 30 | 23 |
| divergent at cut > 5 | 2 | 26 | 20 |
| divergent at cut > 10 | 0 | 19 | 16 |
| divergent at cut > 20 | 0 | 12 | 11 |
| depth-2 trap rank in the top 3, divergent | 0/6 | 11/30 | 8/23 |
| depth-2 trap rank in the top 3, all others | not stated | 16/158 | 12/107 |
| median Maia weight, divergent vs convergent | 0.0357 vs 0.2070 | 0.1318 vs 0.4684 | 0.1344 vs 0.0276 |

The convergent groups are 2 positions under Stockfish 19 and 1 under Stockfish 18, so
the last row carries little weight.

## What this voids

From ADR 016:

- the diagnosis in its title. Stockfish's real rank puts the bait in its top 3 for 2
  of the 32 high-mass positions, so it cannot account for the high-mass stratum;
- "Maia's high bait mass and Stockfish's own preference for the bait coincide 81% of
  the time", and the consequence that analyses on this population "measure the
  engine" unless they residualise against engine rank;
- "only 6 positions have high Maia mass with the bait outside Stockfish's top 3".
  The count is 30.

What survives from ADR 016: the Plan 011 primary result as measured (4.53×, *p* <
0.0001), the failed secondary (depth 2 against depth 1, McNemar *p* = 1.0), the
decision not to claim the pass, and the `score_margin` defect. With the confound gone,
Plan 011 §6's own reading applies again: "ranking lift without depth dependence,
mechanism unclear; diagnose before any gate run." The refusal stands, for that
reason.

From ADR 017:

- the closure of the move-level objective;
- "the divergent region is empty" and "a threshold artifact, not a population". It
  holds 30 positions at the pre-registered cut and 12 above rank 20;
- "the scorer ranks the trap in none of the divergent positions". It ranks it in the
  top 3 in 11 of 30;
- "Maia's confidence about a bait and Stockfish's evaluation of it are close to the
  same signal";
- the abort of Plan 012 at Phase 0, and the rejection of Maia-2/Maia-3 on the grounds
  that a better model cannot disagree with the engine.

What survives from ADR 017: depth 2 never beat depth 1, and ADR 013's traps are real.

The README's arc and [`research-closure.md`](../research-closure.md) narrate both ADRs
as written. They are left as they are until ADRs 016 and 017 are resolved.

## Plan 012 Phase 0, re-run

Plan 012's text is not on disk (`docs/plans/` is gitignored), not in git history, and
not in any transcript on this machine. Its Phase 0 criteria are known only through ADR
017: Phase 0 was "a known-positive check on data already on disk"; divergence is "Maia
bait weight ≥ 0.023 ... *and* the bait outside Stockfish's top 3", with "both
thresholds ... fixed in Plan 012 §4"; Plan 012 carried "a pre-registered abort
threshold of 30 divergent positions". ADR 017 read Phase 0 as failing on two grounds:
the scorer ranked no divergent trap in its top 3, and the divergent count fell to 0
once the rank cut passed 10.

Under that reading, with Stockfish 19's rank, Phase 0 does not abort:

- the divergent population exists, 30 of 188, and persists at stricter cuts: 26, 19
  and 12 at > 5, > 10 and > 20;
- the scorer ranks the trap in its top 3 in 11/30 divergent positions against 16/158
  elsewhere (Fisher *p* = 0.0007) and 14/156 in the low-mass stratum (*p* = 0.0003);
- the 30 equal the abort threshold, so the on-disk pool alone does not fall below it.

The Stockfish 18 column points the same way on the 130 positions it covers: 23
divergent, 8/23 in the top 3 against 12/107 (*p* = 0.009).

Three things keep this from being a positive result for the objective:

- **No depth dependence, as the code predicts.** At depth 1 the same 30 positions
  give 12/30 in the top 3, one more than depth 2. That equality says nothing about
  look-ahead. At `search_depth` 2, `_leaf_score` plays Stockfish's best follow-up and
  evaluates at depth 12 (`research/swindlefish/scoring.py:124-135`); at depth 1, the
  depth-12 search after the reply already contains that follow-up. The two settings
  differ by one ply of curve index, not by what is seen. ADR 016's failed secondary
  (depth 2 against depth 1) has the same explanation. A real look-ahead test varies
  the leaf search depth instead; Plan 002 does that.
- **Shared model.** Divergence is selected on Maia's mass and the scorer runs on
  Maia. Plan 011 §7 warned that a pass under that design describes Maia's
  self-consistency.
- **Old scorer instruments.** The stored depth-1 and depth-2 ranks came from Stockfish
  18, the August lc0 and the pre-v2 curve. The 30 were re-scored under Stockfish 19,
  lc0 0.32.1 with the reset, and the current `winprob_fit.json`
  (`data/depth2_sanity_maia_divergent30_adr024.json`). The trap reached the top 3 in
  15/30 at depth 1 and 16/30 at depth 2, against 12 and 11 stored. Depth 2 moved 3
  traps up and 3 down. The re-score changes three inputs at once and was not
  pre-registered, so it shows the result survives current instruments and attributes
  nothing.

## The lc0 findings

**lc0 carries state between positions.** lc0 0.32.1 keeps search state from one
`position` command to the next. After the history root, child, root, Maia 1500's
prior for the root's grandchild moved by 0.46 against a fresh process. The history
root, grandchild did not reproduce it, so the trigger depends on the exact sequence.
`MaiaEngine.policy` now sends `ucinewgame` and waits for `readyok` before every
position, as the Stockfish wrapper already does.
`tests/test_maia.py::TestAgainstRealEngine::test_policy_does_not_depend_on_the_previous_position`
replays that history.

On the 188-position pool the reset changed nothing. Bait weights with the reset equal
the August weights in all 188 positions. lc0 prints priors to 0.01%, so a change below
0.0001 would not show. The diagnostic evaluates unrelated positions in sequence and
never produces the triggering history. Runs that walk consecutive positions of a game
or children of a scored position can produce it: `maia_delta.py` and the depth-2
scorer. Their August outputs were not re-measured here.

**The lc0 version was never recorded.** No August output names the lc0 build that
produced it. On this machine lc0 0.32.1 and Stockfish 19 were installed on
2026-10-07. Since lc0 0.32.1 reproduces every August bait weight, whichever build
produced those weights gave the same priors here. lc0's reported identity is now
written into the outputs of `trap_weight_diagnostic.py`, `depth2_sanity.py`,
`maia_delta.py` and `narrowness_entropy.py`, under an `engines` key, through
`MaiaPool.identity`.

## The castling and cache-key fixes

lc0 writes castling as king-takes-rook (`e1h1`). `MaiaEngine.policy` kept that
spelling, which never equals python-chess's `e1g1`, so a caller looking up the
standard castling move found no mass. The policy is now keyed by the board's own
move. This changed no conclusion. The 188 bait weights are identical, since every
bait is a capture, and the ADR 002 clock re-run on 12,000 positions moved each
bucket's best-fit rating delta by at most 4 and changed no significance flag.

The eval cache keyed every Stockfish row as `stockfish-18`, whatever binary ran, so
an upgraded binary would have read Stockfish 18's rows. It now keys by the binary's
reported identity. Existing `stockfish-18` rows still match a Stockfish 18 binary.

## Decision

The divergence flag now reads `stockfish_rank`: the bait's place among every legal
reply by Stockfish at the run's depth. Each output names its source under
`divergence_rank_source` and its binaries under `engines`, and reports the divergent
count at cuts 3, 5, 10 and 20. `truncated.reply_rank` keeps its name, which was
accurate. A comment now says it is the opponent's rank.

ADRs 016 and 017 move to "under review (see ADR 024)". They are not rewritten. The
move-level objective is open again, with the result above: a divergent population
exists, the scorer ranks its traps more often than elsewhere, and the ranking shows
no depth dependence.

Plan 012 Phase 1 is not run here.

## Alternatives considered

- **Correct the numbers inside ADRs 016 and 017.** Rejected. The README keeps this
  record so a reader can judge conclusions against the errors behind them, and a
  silent edit would remove the error.
- **Rank with Stockfish 18 only, to match August.** Not possible in full. Stockfish 18
  is no longer installed and the cache covers 130 of 188 positions. Both engines are
  reported, and they agree on direction.
- **Supersede ADRs 016 and 017 now.** Deferred. What replaces them depends on whether
  the depth-independent ranking survives diagnosis, which is new work.
- **Run Plan 012 Phase 1.** Not done. Its cost is in Consequences.

## Consequences

**Phase 1 cost.** Plan 012 budgeted about 4,700 newly sampled positions, about a day
of streaming and probing, against an abort threshold of 30 divergent positions. The
188-position pool came from 800 scanned positions, so ADR 017's 6 divergent is a rate
of 6 per 800, and 4,700 × 6/800 is about 35. That arithmetic is an inference; the
plan's own sizing is not on disk. At the corrected rate of 30 per 800, 4,700
positions would yield about 176 divergent. Engine time measured on this machine with
one Stockfish 19 worker: the trap probe takes 0.3 s per scanned position cold (60
positions in 18 s), so about 24 minutes for 4,700; depth-1 and depth-2 scoring takes
30 s per position cold (30 in 896 s), so about 90 minutes for 176 divergent
positions, or about 9 hours for all of the roughly 1,100 trap positions 4,700 scans
would yield. Streaming time was not measured. The pool on disk already holds 30
divergent positions under Stockfish 19, which equals the abort threshold.

**Next measurement.** The open question is the one Plan 011 §6 named: why does the
scorer rank these traps at depth 1, with no lookahead to the bait? That diagnosis
comes before any gate run or new sampling.

**Instrument defects.** This is the seventh defect that put a confident wrong number
on disk, and the second in this chain of ADRs after ADR 016's `score_margin`. It also
turns one of the two "results that shrank under baseline checks" into a defect:
ADR 016's 4.53× was never shown to be confounded.

**Artifacts.** `data/trap_weight_diagnostic_maia_188_adr024.json` (bait weights,
Stockfish 19 ranks, recorded engines), `data/plan012_phase0_adr024.json` (every number
in this ADR, with per-position rows), `data/depth2_sanity_maia_divergent30_adr024.json`
(the re-score of the 30). August artifacts are unchanged.
