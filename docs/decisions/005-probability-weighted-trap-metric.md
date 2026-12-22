# 005 — Probability-weighted trap metrics work; the plan's dispersion criterion did not

**Date:** 2026-08-01
**Status:** accepted

## Context

[ADR 004](004-trap-support-not-the-cause.md) established that `trap_value` is blind
to how much probability the losing reply carries, and named a probability-weighted
replacement as the next evidence needed.
Plan 004 pre-registered two candidates
and a two-part pass condition **before** the measurement was taken:

```
trap_ev(move)   = Σ_r P(r) · WP(after r)  −  WP(after opponent's best reply)
trap_mass(move) = Σ_r P(r) · 1[ WP(after r) − WP(after best reply) ≥ 0.10 ]
```

1. **Not flat** — median-normalised IQR at least 5× that of `trap_value`.
2. **Responds to support width** — median rises at least 50% from reply width 5 to 20.

Plan 004 named criterion 2 "the one that matters and the one that could fail",
because it is precisely the property `trap_value` lacked.

## The measurement

[`trap_support.py`](../../research/scripts/move_selection/trap_support.py), 50 known escapes, depth 12, candidate multipv 5.

| metric | width | mean | median | IQR | p90 | max |
|---|---|---:|---:|---:|---:|---:|
| `trap_value` | 5 | 0.0105 | 0.0055 | 0.0172 | 0.0255 | 0.0609 |
| `trap_value` | 20 | 0.0104 | 0.0066 | 0.0171 | 0.0244 | 0.0427 |
| `trap_ev` | 5 | 0.0454 | 0.0377 | 0.0266 | 0.0686 | 0.2642 |
| `trap_ev` | 20 | 0.0759 | 0.0704 | 0.0495 | 0.1122 | 0.1608 |
| `trap_mass` | 5 | 0.1577 | 0.0902 | 0.2515 | 0.4041 | 0.6387 |
| `trap_mass` | 20 | 0.3205 | 0.2724 | 0.3584 | 0.6502 | 0.8350 |

**Criterion 2 passed decisively.** Median rise from width 5 to 20:

| metric | median rise |
|---|---:|
| `trap_value` | +20.4% |
| `trap_ev` | **+86.8%** |
| `trap_mass` | **+202.1%** |

Both new metrics clear the +50% bar; the old one does not. The defect ADR 004
identified is fixed. `trap_mass` at width 20 says the modelled opponent walks into
the best available trap **27% of the time at the median position**, which is the
first time the pipeline has produced a number resembling `design.md` §3's motivating
"a 1200 walks into it 40% of the time".

**Criterion 1 failed for both metrics** — and the criterion is broken.

| metric | IQR/median | raw IQR | raw IQR vs `trap_value` |
|---|---:|---:|---:|
| `trap_value` | 2.61 | 0.0171 | 1.0× |
| `trap_ev` | 0.70 | 0.0495 | 2.9× |
| `trap_mass` | 1.32 | 0.3584 | **20.9×** |

Normalising IQR by the median was intended to compare metrics on different scales
fairly. It does the opposite here: `trap_value`'s median is near zero *because it is
degenerate*, which inflates its ratio and hands the broken metric the best score.
The criterion rewards the exact pathology it was written to detect. On raw
dispersion — the quantity the criterion was reaching for — `trap_mass` spreads 21×
wider than `trap_value` and `trap_ev` 2.9× wider.

## Decision

**Adopt `trap_ev` and `trap_mass`; record criterion 1 as a design error in Plan 004,
not as evidence against the metrics.**

**Do not rescore the run against a repaired criterion 1.** Plan 004 fixed its
thresholds in advance specifically so they could not be adjusted after seeing
results, and that constraint binds even when the threshold turns out to be poorly
constructed. The failure is reported as it stands. The adoption rests on criterion 2,
which was pre-registered, was named in advance as the decisive test, and passed
without ambiguity.

**Keep `trap_value`.** It stays in `MoveScore` as the baseline that makes this
comparison direct, and as a regression guard.

## Alternatives considered

- **Declare a clean PASS by repairing criterion 1 and rerunning the numbers.**
  Rejected. Rewriting a pre-registered threshold after seeing the result it produced
  is the failure mode ADR 003 and Plan 004 both exist to prevent, and it is not
  excused by the threshold being wrong — the wrongness is only visible *because* the
  result was seen.
- **Treat the run as a clean FAIL and re-diagnose elsewhere.** Rejected as
  over-literal. Criterion 1 does not measure what it claims to; a metric cannot be
  condemned by an instrument demonstrably inverted with respect to its own goal. The
  named-in-advance decisive criterion passed.
- **Adopt only `trap_mass`, which is far stronger on both readings.** Rejected for
  now. Both are cheap to compute from terms already present, `trap_ev` is the
  quantity the expected-score objective actually consumes, and choosing between them
  on this 50-position sample would be selection on noise.

## Consequences

**Fixed:** the trap metric is now probability-weighted and demonstrably responds to
the reply support becoming able to represent a blunder.

**Not yet established, and the important caveat:** that a metric *moves* is not
evidence it *discriminates*. Nothing here shows `trap_ev` or `trap_mass` separates
escapes from controls, and this run used escapes only — there is no control arm. The
§7 gate remains the test of that, and it has not been re-run.

**Still unpaid — Plan 003's debts, unchanged:** `T` is hand-set rather than fitted,
the `pressure` clamp still collapses bullet and blitz scrambles, reply calibration
(Test 0) is unmeasured, and controls are not severity-matched. All four must be
closed before a gate re-run is informative, since a moving metric fed by an
uncalibrated reply distribution is still measuring the wrong thing.

**Next evidence needed:** pay Plan 003's Phase 2 and 3 debts (fit `T`, remove the
saturation, measure calibration), fix control matching, then re-run the unchanged
§7 gate reporting `trap_ev` and `trap_mass` alongside `delta`.
