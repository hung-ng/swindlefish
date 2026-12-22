# 020 — Fitted narrowness adds no measurable outcome accuracy

**Date:** 2026-08-08
**Status:** accepted
**Closes:** adding objective narrowness (`k`) to the human win-probability curve.
**Follows:** [ADR 019](019-maia-entropy-carries-no-outcome-signal.md), which rejected
the cheap proxy and left direct fitting as the last plausible route.

## Context

Narrowness measures how many engine moves preserve a winning evaluation: the number of
depth-12 / MultiPV-20 candidates scoring at least +150cp from the side-to-move point of
view. It has the strongest unabsorbed gradient found in the earlier gate work. Positions
with few holding moves were thrown roughly 19 times as often as positions with many, and
ADR 019 showed that the relationship was neither time trouble in disguise nor recoverable
from a cheap Maia-policy statistic.

That finding did not establish that `k` improves the calibrated probability of the game
outcome after evaluation, ratings, and clocks are already known. Testing that question is
expensive in both research and product terms. Every row needs a local engine search. In
the product, Lichess review would move from an effectively instant `%eval`-based grade to
about 13 seconds for an 80-ply game on an 8-core machine; slower or non-threaded hosts can
take much longer. Chess.com analysis would search both players' plies instead of only the
reviewed player's, approximately doubling its current work.

A falsification-first pilot therefore pre-registered a 100k-row continuation gate before
searching. The candidate had to improve held-out log-loss by at least **0.0030** against a
matched fourteen-feature control fitted on the same games. Calibration deciles also had
to remain within ±3pp, no fixed regional residual could regress by more than 1pp, and the
existing shape checks had to pass. Only a passing pilot authorised the 500k search.

## What was measured

The January 2025 production source was replayed to the same **4,000,017-position**
boundary used for the fitted curve. A deterministic whole-game sample retained 500,020
positions from 7,741 games, with a nested pilot of **100,004 positions from 1,540 games**.
The largest distribution-share difference from production was 0.446pp, below the 2pp
abort bar, and FEN replay produced no mismatches.

Six Stockfish 18 workers searched all 100,004 pilot positions at the evidence-bound
depth-12 / MultiPV-20 settings in **259 minutes**, with zero unresolved errors. Both
models used the same deterministic game-level 80/20 split:

| Model | Held-out log-loss |
|---|---:|
| Matched fourteen-feature control | 0.57695544 |
| Control + fitted `log1p(k)` | 0.57693922 |

The apparent improvement was **0.00001622**, about 185 times smaller than the 0.0030
continuation threshold. The game-clustered bootstrap 95% interval for candidate minus
control was **[−0.00008616, +0.00005335]**, crossing zero. The `log1p(k)` coefficient was
0.01123 with standard error 0.01131 (**z = 0.99**).

The candidate's maximum calibration-decile error was **5.24pp**, so the calibration gate
also failed. Its largest fixed-region absolute regression was 0.275pp, within the 1pp
bar, and all monotonicity and sparse-extreme checks passed. The pilot failed exactly as
pre-registered, and the search command mechanically refused the 500k continuation.

## Decision

**Do not add narrowness to the probability curve.** `k` remains a separate explanation
of how difficult a winning position may be to hold; it does not alter the calibrated
outcome probability.

The production fourteen-feature curve, coefficients, goldens, search settings, and
public accuracy claims remain unchanged. The curve is considered mature absent new
evidence: the remaining known feature proposals have either failed direct measurement or
are too small to justify their complexity and product cost.

The 19× throw-rate gradient is not retracted. It answers a different question. Narrowness
describes move-level fragility, while this experiment shows that it adds no measurable
game-outcome information after the shipped curve's evaluation, rating, and clock features
are known.

## Alternatives considered

- **Run the 500k search despite the failed pilot.** Rejected. The measured gain missed
  the continuation bar by roughly two orders of magnitude and its uncertainty includes
  zero. Continuing would discard the stopping rule after seeing the result.
- **Ship one curve containing `k`.** Rejected. It would delete instant Lichess grading
  and roughly double chess.com search work in exchange for no measurable accuracy.
- **Ship separate with-`k` and without-`k` curves.** Rejected. It would preserve a quick
  first result, but the displayed probability would change as analysis completes and
  whole-game figures would have two incompatible meanings. A null accuracy result cannot
  justify that conceptual and interface burden.
- **Offer an opt-in deeper probability pass.** Rejected as a probability feature for the
  same evidential reason. Narrowness may still be computed and shown as its existing,
  separate analysis signal.
- **Replace `k` with Maia policy entropy.** Already rejected by ADR 019: entropy tracks
  `k` but has intercept-level `threw` log-loss on its own.

## Consequences

**Makes easy:** one probability with one interpretation; instant Lichess grading; no
additional chess.com search; and a clean boundary between calibrated outcome likelihood
and engine-derived position fragility.

**Makes hard:** the interface cannot summarize narrowness by folding it into a single
probability. It must continue to explain `k` separately and avoid implying that a narrow
position has a proven probability discount beyond what the curve already reports.

**Research closure:** merely enlarging this same experiment is not a reason to reopen the
decision. Reopening requires genuinely new evidence — for example, a materially different
and pre-specified difficulty feature, a new target that matches the product claim, or an
independent dataset showing an effect large enough to justify search latency.

**Artifacts:** `research/scripts/narrowness/extract_narrowness_sample.py`,
`research/scripts/narrowness/search_narrowness.py`, `research/scripts/narrowness/fit_narrowness.py`, and their
tests. Generated corpora, search checkpoints, and reports remain reproducible research
data rather than committed product source.

**No coefficients moved and no public product gate was spent.**
