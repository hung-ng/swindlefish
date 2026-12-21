# Documentation

Start with the [app guide](../app/README.md) for build settings and an explanation of the scores. The public build uses v2 and classical Stockfish 16 at depth 12.

## What the models predict

- [Opening forecasts](openings.md) test how opening choice, familiarity and time spent affect predictions. The [follow-up](opening-continuity.md) checks for artificial score changes. The [complete-game study](opening-games.md) found a small gain overall and a [loss in very short games](opening-short.md).
- [Opening tactics](opening-tactics.md) tests whether human reply patterns, adaptive forecasts or an immediate return to v6.1 when mate is available can recover that loss.
- [October checks for the private build](october-check.md) compare warning calibration and clock adjustments on another 16,000 games with verified starting clocks.
- [December arenas and smaller Maia-3 builds](extension.md) test move predictions on later games, compare clock rules and measure browser memory and speed.
- [Private Maia-3 candidate](candidate.md) tests move predictions, mistake warnings and clock adjustments on 12,000 separate November games.
- [Nine follow-up experiments](next.md) test human move prediction, time pressure, search, tablebases and transfer to Chess.com.
- [Grading study](grading.md) compares expected scores on 2,000 November games and explains the [December decision](grading-december.md).
- [Review of the December changes](december-review.md) records the errors found, their effects on earlier studies and the checks for each fix.
- [Depth study](depth11.md) compares three search settings and audits disputed grades.
- [Full reviews](v62-experiments.md) test how well the app predicts human moves and timeouts. See the [Maia setup](v62-maia.md#local-setup) before building a private trial.
- [V6.1](v61-experiments.md), [v6](v6-experiments.md), [v5](v5-experiments.md) and [v4](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md) give the evidence for each model.

## Code and earlier decisions

[Architecture](architecture.md) covers the packages, inputs and data flow. The [decision records](decisions/README.md) explain which experiments changed the design. Read [ADR 022](decisions/022-eval-alignment-defect.md) before interpreting the early accuracy numbers.

The [original design](design.md) describes a move selector. The [investigation](research-closure.md) explains why the app grades played moves instead. [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) reopens two conclusions about traps after a ranking error.
