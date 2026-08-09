# 021 — Mating-material bounds constrain rules-impossible scores

**Date:** 2026-08-09
**Status:** accepted
**Follows:** [ADR 018](018-curve-features-v2.md), whose fitted mate/clock
interactions remain unchanged.

## Context

The fourteen-feature curve knows evaluation, ratings, clocks, and whether the
evaluation is mate. It does not know the pieces on the board. That omission lets
the fitted low-clock penalty produce scores outside the results chess permits.

With both players rated 1600, White to move in K+Q against a lone king, a forced
mate evaluation, and clocks of 2s against 60s, production returned
**0.23160104** for White. Black cannot deliver checkmate on the board or after
White's flag falls, so White's expected score cannot be below 0.5. The same
defect inflated Clock Tax: neutralising White's clock from 2s to 60s reported a
0.73135-point cost, even though the position cannot be lost by play or flag.

This is not a missing fitted feature. The consequence of flag fall depends on
the legal mating possibilities of the whole position, information absent from
the fitting rows. A sigmoid also has an unconditional (0, 1) range and cannot
express a position-specific floor or ceiling. Refitting the same inputs cannot
recover the rule.

## Decision

Apply a rules-derived bound after the fitted sigmoid in `practicalScore`:

| Scoring side can mate | Opponent can mate | Score interval |
|---|---|---|
| yes | yes | [0, 1] |
| yes | no | [0.5, 1] |
| no | yes | [0, 0.5] |
| no | no | exactly 0.5 |

`PracticalInput` carries optional `fen` and `side` fields. The production review
pipeline always supplies both; generated goldens and focused no-board fixtures
omit them and continue to exercise the unbounded fitted port. The feature vector,
coefficients, and generated goldens do not change.

`matingMaterial.ts` implements a one-colour `canMate(fen, side)` predicate over
the whole position. This is not `chess.js.isInsufficientMaterial()`, which asks
the different, two-colour question of whether the current game is already a dead
draw. The predicate mirrors the conservative material guarantees of
[`python-chess.Board.has_insufficient_material(color)`](https://python-chess.readthedocs.io/en/stable/core.html):

- a pawn, rook, or queen can mate;
- bishop plus knight and two or more knights can mate;
- a lone knight cannot mate a bare king or king and queen, but enemy pawn,
  knight, bishop, or rook material can supply a cooperative mating net;
- bishops alone cannot mate only when every bishop on the board occupies one
  colour complex and no pawn or knight remains anywhere; and
- a bare king cannot mate.

Two knights count as mating material because the governing standard is whether
**any** legal mating sequence exists, not whether mate can be forced. This follows
[FIDE 6.9](https://handbook.fide.com/chapter/e012023); current
[Chess.com timeout guidance](https://support.chess.com/en/articles/8557986-my-opponent-ran-out-of-time-why-was-it-a-draw)
also treats two knights as capable of winning when the opponent flags.

The implementation is deliberately conservative. It may answer “can mate” in a
fortress or forced line where mate is actually unreachable, retaining the fitted
score. It must not answer “cannot mate” where a legal mating line exists, because
that would impose an invalid bound. Malformed FEN board fields fail open to the
unbounded score.

Move grading uses the board on each side of the move. The before-score receives
the pre-move FEN; the after-score receives `fenAfter` while retaining the mover's
colour as its score perspective. Reusing the pre-move material is wrong when a
capture removes the opponent's final mating piece or a pawn promotes.

The bound applies symmetrically despite resignation. FIDE 5.1.2 uses the same
mate-possibility exception for resignation, but imported platforms can encode
resignation or administrative results differently. The curve models results
attainable by chess play and flag fall; it does not reserve probability mass for
platform-specific administrative outcomes on either side.

## Measurement

The reported K+Q versus K case now returns exactly **0.5**. Its 2s-to-60s Clock
Tax falls from **0.73135** to **0.46295**. The residual is expected: the clamp
enforces the legal interval but does not refit the interior probability of the
mating side converting before its clock falls.

The bound is a floor, not a replacement. Holding that position fixed and sweeping
only the mating side's clock, the fitted curve crosses 0.5 at about **6s**; below
it every clock reads exactly 0.5, and above it the curve passes through untouched:

| Mating side's clock | 1s | 2s | 5s | 10s | 20s | 60s | 300s |
|---|---|---|---|---|---|---|---|
| Reported | 0.5000 | 0.5000 | 0.5000 | 0.7105 | 0.9028 | 0.9629 | 0.9835 |

So a comfortable clock is still separated from a tight one, and only the region the
rules forbid is flattened. The flattening below the crossover is the same interior
residual noted above — at 2s the mating side usually mates, so 0.5 remains a correct
floor rather than a sharp estimate.

The 4,000,017-row fitting parquet has no FEN column, so the production
**0.57500273 held-out log-loss was not and cannot be revalidated from that
artifact**. No unchanged-held-out claim is made.

Instead, an independent audit applied python-chess's predicate to the
deterministic FEN pilot recovered for the narrowness experiment:

| Same-row outcome-impact measure | Result |
|---|---:|
| Rows | 100,004 |
| Bound fired | 25 |
| Unbounded log-loss | 0.58396459 |
| Bounded log-loss | 0.58392688 |
| Bounded − unbounded | **−0.00003771** |
| Pre-registered `abs(delta) < 0.0001` | **pass** |

This is a same-row impact sample, not held-out validation: the recovered sample's
game identifiers do not reproduce the production split.

All **9,408** no-FEN goldens remain unchanged. The completed repository gates were:

- app: **53 files / 522 tests passed**;
- production TypeScript and Vite build passed; and
- research: **321 tests passed**.

## Alternatives considered

- **Refit with material features.** Rejected. The fitting corpus has no board,
  and no combination of the existing inputs identifies whether flag fall means
  a loss or draw. The required constraint is outside the fitted hypothesis class.
- **Clamp at review call sites.** Rejected. Clock Tax and move grading subtract
  separate curve evaluations. Bounding their difference cannot recover the result
  of bounding each branch before subtraction, and future consumers could forget
  the invariant.
- **Use `chess.js.isInsufficientMaterial()`.** Rejected. K+Q versus K is not an
  immediate dead draw, but the lone-king side still needs its one-sided ceiling.
- **Use a side-only material list.** Rejected. A lone bishop or knight can
  sometimes mate with help from enemy blocking material; mating possibility is a
  property of the whole position. A side-only list also misclassifies two knights.
- **Solve arbitrary helpmate reachability.** Rejected. Fortress and forced-line
  analysis is much more expensive and unnecessary for the cheap, provable cases
  behind this defect. Uncertainty safely preserves the existing score.

## Consequences

Expected scores, move costs, timelines, verdicts, and Clock Tax now share one
rules-derived invariant because the clamp lives at the model boundary. Captures
and promotions use their actual post-move material. Positions where both colours
retain mating material are unchanged.

Placing the clamp inside `practicalScore` is necessary but not sufficient: a
consumer that never calls the function cannot inherit the bound. `buildTimeline`
reconstructed its after-score as `scoreBefore - cost`, and because `gradeMove`
floors `cost` at zero, a bound that *raises* the score was silently discarded — a
queen capture leaving K+Q against a bare king still displayed 0.77 for the side
that cannot win. `GradedMove` now returns `scoreBefore` and `scoreAfter` directly
and the timeline reads them. The general rule this confirms: the bound is not
idempotent under subtraction, so any consumer reconstructing a score by arithmetic
on `cost` reintroduces the defect.

The browser prediction path is no longer only a pure port of `fit.py`:
`buildFeatures` remains identical, while `practicalScore` may clamp the sigmoid
when FEN context is present. Any future prediction caller that omits either `fen`
or `side` receives the historical unbounded number, so production propagation is
covered by explicit pipeline tests.

The clamp fixes legality, not sharpness. A score raised to 0.5 may still understate
how likely the mating side is to convert, and no claim is made that the full-corpus
calibration figure was re-measured.

**No coefficient or golden moved. Engine depth, MultiPV, and narrowness remain
unchanged.**
