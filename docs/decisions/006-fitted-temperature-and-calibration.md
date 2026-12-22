# 006 — A fitted temperature, an unflattened clock axis, and the first Test 0

**Date:** 2026-08-01
**Status:** accepted

## Context

Three debts had been outstanding since Plan 002 and were re-scheduled by
Plan 003 Phases 2 and 3, which never ran because
Phase 1's falsification point fired ([ADR 004](004-trap-support-not-the-cause.md)).
[ADR 005](005-probability-weighted-trap-metric.md) gave the pipeline a trap metric
worth gating on, which made the debts worth paying:

1. `temperature()` was hand-set and never fitted, despite Plan 002's own "done when"
   criterion requiring it.
2. The clock axis was nearly flat — three very different scramble regimes produced
   almost the same `T`.
3. Test 0 (reply calibration) had been listed by Plan 002 and scheduled by Plan 003,
   and had never once been reported. `design.md` §7 puts it first because a
   miscalibrated `P(reply)` makes the expected-score sum meaningless.

## Correction: the flat clock axis was not the `[0,1]` clamp

Plan 003 attributed the flatness to `pressure` being clamped to `[0,1]` and specified
"remove the `pressure` saturation" as the fix. **That diagnosis is wrong.** The
values in the plan's own table are 0.067 and 0.083 — comfortably inside `[0,1]`, so
the clamp never engages for them.

The actual cause is that the scramble factor was **linear** in remaining time
resource, `1 + gain · (1 − resource)`, which is bounded above by `1 + gain`. Every
severe scramble had already saturated that ceiling, so they compressed together:

| regime | pressure | old `T` | new `T` |
|---|---:|---:|---:|
| 1500 comfortable (300s of 300+0) | 1.000 | 94.5 | 94.5 |
| 1500 blitz scramble (20s of 300+0) | 0.067 | 226.8 | 2079.0 |
| 1500 bullet scramble (5s of 60+0) | 0.083 | 224.4 | 1653.8 |

A 4× difference in real urgency was rendered as a 1% difference in `T`.

**Fix:** make the factor reciprocal, `1 + gain · (1/resource − 1)`, which is
unbounded as the clock runs out, with `SCRAMBLE_FLOOR = 0.02` clamping the resource
from below so `T` stays finite at zero clock. (The `[0,1]` clamp is retained at the
*top*: more than a full time allocation remaining does not make a player sharper than
comfortable.)

## Prerequisite: `moves.parquet` could not support the fit

`data/moves.parquet` carried `stm_clock` but neither `base_seconds` nor `increment`,
so `pressure()` was uncomputable — a 20-second clock is comfortable in 60+0 and
desperate in 600+0. Plan 001 Phase 4 had no need for them because it only compared
Maia networks against each other.

Re-extracted with those columns and with `--min-rating` / `--max-rating` flags:
18,000 positions over 1,996 games, ratings **1101–2198** across 43 distinct time
controls. The rating widening matters — Plan 001's 1300–1700 restriction existed to
give Maia ±200 of headroom, an argument specific to comparing Maia networks. Fitting
inside it and then gating across it would extrapolate beyond the data's support
invisibly.

## The fit

[`fit_temperature.py`](../../research/scripts/move_selection/fit_temperature.py), 4,000 positions at depth 12, top-20 replies. `T` is
fitted by maximising the log-likelihood of the move the human actually played.

Three design choices, each guarding a specific way the number could have been fake:

- **Held out by game, not by position.** Consecutive positions in a game share a
  player, an opening and a skill level; a positional split would put near-duplicates
  on both sides and report a training score as held-out.
- **Out-of-set moves are kept at a floor**, not dropped. Dropping them would select
  exactly the positions the model already explains and inflate every likelihood here.
  Coverage was 97.1% at top-20.
- **The engine stage is separated from the parameter search.** Stockfish's output does
  not depend on the parameters, so the entire grid costs one pass.

| parameters | train LL | held-out LL |
|---|---:|---:|
| hand-set (base 90, slope 0.0005, gain 1.5) | −2.6930 | −2.6248 |
| **fitted (base 20, slope 0.00025, gain 2.5)** | −2.4137 | **−2.3423** |

**Held-out improvement: +0.2825 nats/move.**

An earlier run of this fit reported base 40 / slope 0.001 / gain 1.0 at
+0.2371 nats. Two of those three parameters sat on grid **edges**, which is a
statement about the grid rather than about the data. The grid was widened and the
optimum moved to the interior. `fit_temperature.py` now emits an explicit boundary
warning so a truncated search cannot be silently reported as an optimum again.

Under the fitted parameters the three regimes are 20.5 / 738.0 / 584.2 — the Phase 2
"three distinguishable temperatures" criterion is met, and the fitted `gain` of 2.5 is
*higher* than the hand-set 1.5, so the data wants a stronger clock response than was
guessed, not a weaker one.

## Test 0 — calibration

[`calibrate_replies.py`](../../research/scripts/move_selection/calibrate_replies.py), same 4,000 positions, 75,037 predictions. Every
modelled reply is scored, not only the played one: a model claiming 0.6 for a move
nobody plays is miscalibrated too.

| regime | n predictions | ECE |
|---|---:|---:|
| all | 75,037 | **0.0110** |
| comfortable (`pressure > 0.5`) | 48,510 | 0.0112 |
| scramble (`pressure < 0.1`) | 4,160 | 0.0241 |

Hand-set baseline ECE over the same predictions is **0.0259**, so fitting more than
halves calibration error. Calibration is roughly twice as bad in scramble as in
comfortable play, which is the expected direction.

**The aggregate number hides a real defect, and it is recorded here so it is not
discovered later as a surprise.** The model is systematically *overconfident* at the
top of the range:

| regime | predictions ≥0.5 | share | predicted | observed | gap |
|---|---:|---:|---:|---:|---:|
| all | 749 | 1.0% | 0.765 | 0.591 | **−0.174** |
| comfortable | 443 | 0.9% | 0.771 | 0.562 | **−0.209** |
| scramble | 35 | 0.8% | 0.662 | 0.686 | +0.023 |

When the model says a reply is 77% likely, it is played 56% of the time. ECE stays
low only because such predictions are 1% of the total. This matters more than its
weight suggests: high-confidence predictions arise in forced and near-forced
positions, which is exactly where the expected-score sum leans hardest on a single
`P(reply)`.

## Decision

**Adopt the reciprocal scramble factor and the fitted parameters as the defaults for
the gate re-run.** Phase 2's and Phase 3's "done when" criteria are met: `T` is fitted
rather than guessed, the improvement is measured on held-out data against the hand-set
baseline, the three regimes are distinguishable, and calibration is measured and
recorded in both regimes.

**Do not treat calibration as closed.** The high-confidence tail is a known,
quantified defect carried into the gate rather than fixed here, because fixing it
means changing the model's functional form — a different decision needing its own
evidence, and one that should not be made in the same pass that fitted the current
form.

## Alternatives considered

- **Keep the linear scramble factor and fit only `gain`.** Rejected. No `gain`
  separates 20s-of-blitz from 5s-of-bullet, because the ceiling is `1 + gain`
  regardless; the compression is structural.
- **Report the first fit (base 40 / slope 0.001).** Rejected — two parameters on grid
  edges, so it described the grid, not the data.
- **Fit on the existing 1300–1700 `moves.parquet` without re-extracting.** Rejected.
  `pressure()` is uncomputable without `base_seconds`, and the rating range would
  extrapolate under the gate.
- **Fix the high-confidence overconfidence now, by flooring or by a shrinkage term.**
  Rejected for this ADR. It is a change of functional form dressed as a tweak, and
  choosing the correction on the same 4,000 positions that just fitted the parameters
  would be selection on noise.
- **Report ECE alone.** Rejected. A single weighted average is exactly the statistic
  that hides a defect concentrated in 1% of predictions.

## Consequences

**Closed:** all three of Plan 003's Phase 2 and Phase 3 debts. The clock axis
discriminates, `T` is fitted with a held-out margin, and Test 0 has been reported for
the first time in the project's history.

**Still open before the gate is informative:** controls are **not**
severity-matched — ADR 003's original caveat, untouched by this work, and the reason
the AUC half of the gate still cannot be read.

**Carried into the gate as a known defect:** high-confidence reply predictions are
overconfident by ~17pp.

**Next evidence needed:** severity-matched controls in [`sample_swindles.py`](../../research/scripts/move_selection/sample_swindles.py),
then the unchanged §7 gate re-run reporting `trap_ev` and `trap_mass` alongside
`delta`.
