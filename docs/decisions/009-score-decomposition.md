# 009 — The scramble AUC is a position-level signal, with real move-level signal on top

**Date:** 2026-08-01
**Status:** accepted, amended by [011](011-position-signal-is-mostly-clock.md) — the
between/within decomposition below stands, but the AUC 0.820 headline is largely
clock advantage, and the effect size conditional on clock is 0.626

## Context

[ADR 008](008-gate-rerun-fair-test.md) left one number unexplained. On
severity-matched samples where Stockfish's evaluation is uninformative in both arms
(AUC 0.497 and 0.498), practical score separates escapes from controls at **0.820 in
scramble** and 0.582 in comfortable play — while changing essentially no top-three
rankings (+1.0pp and +0.3pp).

Plan 005 pre-registered three hypotheses
before measuring, and deliberately deferred ChessMimic: ADR 008's mechanism is that a
*sharper* reply model collapses the ranking, and ChessMimic is a *better* human
predictor, so it plausibly worsens the very margin it would be adopted to fix.

`validate_scoring.py` keeps only `ranked[0].practical_score` — one number per
position — so the existing AUC cannot distinguish a position-level signal from a
move-level one. [`decompose_score.py`](../../research/scripts/move_selection/decompose_score.py) keeps the full per-candidate vector and
splits the variance.

## The measurement

Both severity-matched samples, fitted temperature, reply width 20.

| quantity | comfortable | scramble |
|---|---:|---:|
| whole-score AUC (max, as the gate reports) | 0.589 | 0.816 |
| **between-position AUC** (position mean) | 0.558 | **0.820** |
| centred AUC (within-position sd) | 0.535 | 0.576 |
| centred AUC (within-position range) | 0.537 | 0.580 |
| within-position spread, escapes (mean / median) | 0.0256 / 0.0185 | 0.0218 / 0.0081 |
| within-position spread, controls (mean / median) | 0.0223 / 0.0163 | 0.0114 / 0.0057 |
| scored candidates, escape / control | 4.49 / 4.56 | 4.25 / 4.23 |
| legal moves, escape / control | 24.7 / 24.5 | 10.0 / 11.2 |

**The candidate-count confound is ruled out.** Plan 005 named it as H3's likely
driver: if escape positions offered more candidates, a max-based score would be
inflated independently of any swindle. They do not — scored candidates match to two
decimal places in both regimes, and legal-move counts are close.

## Verdict: H1's mechanism, and H2's signal, in the same data

**The scramble headline is entirely position-level.** Between-position AUC of 0.820
reproduces the whole-score 0.816 to within 0.004. Removing the per-position mean
removes essentially all of the reported separation. This is H1's mechanism, confirmed
in the regime where the effect is large: practical score at a scramble is answering
*"is this position one a human escapes from?"* — not *"which move here is better?"*

**But there is real within-position signal too, and it is not an artifact.** Centred
AUC reaches 0.576–0.580 in scramble, clearing Plan 005's pre-registered 0.55
threshold. Escape positions carry roughly **twice** the within-position spread of
controls (0.0218 versus 0.0114). That holds on medians as well as means (1.42× versus
1.91×), so it is not driven by a few outliers, and legal-move counts are matched, so
it is not a mobility artifact.

Plan 005 wrote H1 and H2 as alternatives. They are not: **the position-level signal
dominates, and a smaller move-level signal sits on top of it.** The script's verdict
line reports H2 for scramble because the centred threshold is met; that is correct as
far as it goes but understates the finding, since it does not also report that
between-position AUC reproduced the headline.

**Comfortable play is weak on every reading.** Whole 0.589, between 0.558, centred
0.537, spread ratio only 1.15×. The mechanical H3 verdict there is an artifact of the
0.03 reproduction band (the gap is 0.031); nothing in that regime clears any bar
meaningfully, and the honest summary is "no strong signal of either kind."

## Decision

**Do not adopt ChessMimic next.** The diagnosis it was queued to fix is now known to
be, at most, the smaller half of the effect. Spending an unverified dependency on the
move-level signal while the dominant signal is position-level would be optimising the
wrong term.

**Pursue both findings, cheapest first.**

1. **Flatten the temperature deliberately and measure the trade.** H2's follow-on,
   and it needs no new dependency. The fitted `T` maximises reply likelihood; ADR 008
   showed the resulting sharpness collapses the ranking. Sweep `T` above its fitted
   optimum, record the calibration cost in nats against the top-three margin, and see
   whether any point trades acceptable predictive accuracy for ranking headroom. The
   answer may well be no — that is worth knowing for a few hours of compute.
2. **Treat the position-level signal as a real result.** AUC 0.820 for "this position
   is swindleable" is strong, honestly measured, and does not require out-ranking
   Stockfish. It supports study selection and live "complicate now" guidance — a
   different product from the one `design.md` §3 proposed, and one the evidence
   actually backs.

**Do not change the §7 gate.** It stays failed at its pre-registered thresholds. The
position-level signal is a different claim, not a passing grade on the original one.

## Alternatives considered

- **Declare H1 and design the position-level product now.** Rejected as premature.
  The centred AUC cleared its pre-registered threshold; discarding that because the
  other signal is larger would be ignoring a result the plan committed to reading.
- **Declare H2 and go to ChessMimic.** Rejected. Between-position AUC reproducing the
  headline is the dominant fact, and Plan 005 existed precisely to avoid spending the
  dependency before knowing this.
- **Re-run with a wider reproduction band so comfortable reads as H1.** Rejected —
  adjusting a pre-registered band after seeing which side of it a number fell on is
  the failure mode ADR 003 and ADR 005 both exist to prevent. The band stays; the
  narrative records that the comfortable regime is weak on every reading anyway.
- **Blame the comfortable/scramble gap on mate saturation.** Not supported here. The
  secondary sample is 68.2% mate-saturated ([ADR 007](007-severity-matched-controls.md)),
  which is why its *eval* AUC of 0.498 is uninformative — but the decomposition
  compares practical score against practical score within the same sample, so
  saturation does not manufacture a between/within split.

## Consequences

**Explained:** ADR 008's paradox. A score can separate outcomes strongly while
changing no rankings when it is measuring the position, not the move. That is what
scramble does.

**Newly established:** escape positions carry about twice the within-position score
spread of controls in scramble. There is something move-level to find; it is small,
and it is currently suppressed by a reply distribution sharp enough to predict human
moves well.

**Reframed:** the project has a defensible result — a position-level swindleability
signal at AUC 0.820 — that is not the result `design.md` set out to get. Whether that
becomes the product is a scoping decision, not a measurement one.

**Next evidence needed:** the temperature-flattening sweep, reporting held-out
calibration cost against top-three margin. If no point on that curve buys ranking
headroom at acceptable calibration cost, the move-level objective is likely dead at
depth 1, and the position-level signal is what this project is.
