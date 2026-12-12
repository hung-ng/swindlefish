# 023 — A one-move human look-ahead adds no outcome accuracy

**Date:** 2026-12-11
**Status:** proposed
**Closes:** multi-ply human rollouts as a curve feature, unless new evidence reopens it.
**Follows:** [ADR 022](022-eval-alignment-defect.md), whose aligned rows made this test
possible, and [ADR 020](020-fitted-narrowness-adds-no-outcome-accuracy.md), which tested
a static difficulty feature on the same sample.

## Context

ADR 022 found that the fitting rows carried the eval after the move being played. That
leak is a free one-ply look-ahead, and on the full 2025-01 corpus it is worth 0.0039
held-out log-loss. Aligned rows can measure the leak directly: the eval written after
move N is the true one-move-ahead value, an oracle the product never has at decision
time.

The question was whether a human model can recover part of that oracle. The product
could compute it: Stockfish scores every candidate move, Maia-1 weights them by how
likely a player of this rating is to choose each one, and the curve reads the result.
If one move of human look-ahead recovered a useful share of the oracle gain, a
multi-ply rollout study would be worth its cost. If it recovered none, the rollout
study would only repeat the failure at higher cost.

The test was pre-registered in `data/lookahead_prereg.json` before any engine search.
The only amendment was also recorded before any search
(`data/lookahead_prereg_amendment.json`): the installed engine is Stockfish 19, not
the Stockfish 18 the brief named.

## What was measured

Sample: whole games from the ADR 020 pilot in ascending sample rank, until at least
20,000 aligned decision rows. That gave 309 games and 20,007 rows. The split is
`split_by_game(game_id, 0.2, seed 0)`: 248 train games (16,093 rows) and 61 test games
(3,913 rows).

Every row's decision position was searched by Stockfish 19 at depth 12, MultiPV 20,
with 4 workers at 1 thread and 64 MB hash. Maia-1 at the network nearest the mover's
rating gave the full legal-move policy at 1 node, renormalised. Unsearched moves took
the worst searched line's win probability.

Models, all refitted by IRLS on the train games:

- **control:** the fourteen ADR 018 features on the decision-time eval, with clocks
  credited `+40 × increment`;
- **oracle:** the same features on the eval after the move actually played;
- **A:** control plus the logit of Maia's expected post-move win probability and the
  Maia-weighted standard deviation of post-move win probability;
- **B:** control plus Maia's mass on moves within 0.05 win probability of the best line
  (findability);
- **C:** control plus A and B. C was the gated candidate.

Gate: C must recover at least 30% of the oracle gain, and the upper bound of its
500-resample game-clustered bootstrap 95% CI (seed 1) against the control must be
below 0.

| Model | Held-out log-loss | Change vs control | 95% CI |
|---|---:|---:|---|
| control | 0.60507 | | |
| oracle | 0.59831 | −0.00676 | [−0.00953, −0.00430] |
| A | 0.60691 | +0.00184 | [−0.00192, +0.00556] |
| B | 0.60389 | −0.00118 | [−0.00222, −0.00023] |
| **C** | **0.60690** | **+0.00183** | **[−0.00173, +0.00583]** |

C recovered −27% of the oracle gain against the 30% bar, and its CI upper bound was
+0.0058 against the bar of below 0. **Both conditions failed.** A improved train
log-loss from 0.5746 to 0.5724 and worsened test, which is overfitting, not signal.

Sanity checks passed: the oracle beat the control; on 3 positions the depth-12 top
line's sign agreed with a fresh depth-16 search; Maia policies covered every legal
move and summed to 1 within 2e-16 after renormalising (0.9993 to 1.0007 before);
every line reached depth 12.

**One deviation, recorded before any log-loss was computed.** Row 12496 (game 191)
never finished at depth 12 / MultiPV 20: two 40-minute attempts timed out. The
pre-registration had no rule for an unsearchable row, so it was dropped from all five
models alike, leaving 20,006 rows. One row cannot move a verdict whose CI is this far
from the bar.

Search took 172 minutes: 85 for the main pass and 87 retrying two rows whose search
stalled. The analysis took 2 seconds.

## Decision

**Do not add a human look-ahead to the curve, and do not run the multi-ply rollout
study.** The one-move version is its cheapest and most direct form, and it recovered
nothing: Maia's view of the next move tells the curve less than the noise it adds.

B's small gain is an observation, not a result: B was not the gated candidate, and
its 17% of the oracle gain on 61 test games would need its own pre-registration. It
also costs a MultiPV 20 search plus a Maia pass per position, so it cannot meet the v3
rule that optional features add no runtime cost. Findability stays available as
explanatory text in the review, where it needs no accuracy claim.

## Alternatives considered

- **Run the rollout study anyway.** Rejected. Deeper rollouts compound the same human
  model whose first step added nothing, and each ply multiplies engine cost.
- **Ship B.** Rejected for the reasons above: not the gated candidate, small sample,
  and a search cost the curve has avoided since ADR 020.
- **Re-run C on a larger sample.** Rejected as a reason to reopen. C's point estimate
  is on the wrong side of zero; a larger sample would narrow the CI around a null.

## Consequences

**Makes easy:** the curve stays a function of eval, ratings, clocks and time control,
readable instantly from a `%eval`-annotated game.

**Makes hard:** nothing in the curve captures how hard the next move is to find. That
stays a review explanation, alongside narrowness (ADR 020).

**Reopening** requires a different human model (for example one conditioned on clock
and move history), a pre-specified feature other than A, B or C, or an independent
dataset showing a gain large enough to justify per-position search.

**Instrument notes.** The lc0 wrapper keys castling as king-takes-rook (`e1h1`). The
probe converted castling to standard UCI itself, so this result is not affected; the
wrapper defect is being fixed and checked against earlier Maia-based ADRs separately.
The oracle gain on this 61-game test split (0.0068) is larger than the full-corpus
figure (0.0039), which is within what a small split allows.

**Artifacts:** `research/scripts/lookahead_probe.py` (commands `search` and
`analyse`). The pre-registration, amendment, search checkpoint and report stay in the
gitignored `data/` as reproducible research data.

**No coefficients moved and no public product gate was spent.**
