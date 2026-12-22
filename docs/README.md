# Documentation

## Run a review

The [public app](../app/README.md) uses v2 and classical Stockfish 16 at depth 12.
The [private trial](../app/README.md#predicting-moves-and-timeouts) uses v6.1
and the original Maia networks. Follow the [local setup](v62-maia.md#local-setup)
before running `npm run dev:trial` in `app/`. Maia-3 has a
[separate private build](candidate-reproduction.md#build-the-private-app).

The [app tests](../app/README.md#verification) and [research tests](../README.md#research-setup)
run without the private networks. The [artifact guide](artifacts.md) lists
the model exports, test fixtures and study inputs to keep.

## Decisions still open

- **Grading.** The [November comparison](grading.md) selected unchanged v6.1
  for the [December check](grading-december.md). The result is pending.
  [Verify the frozen inputs](grading.md#reproduction) before running the check.
  The December Maia-3 games test move prediction, a separate question.
- **Opening scores.** [Two corrections](opening-tactics.md) await a test on
  another month of 3+0 games. [Verify the selected fits](opening-tactics.md#reproduction)
  before using a new sample. Neither correction ships in the app.

## Completed studies

Each row links the findings to the inputs and commands for that study.
Check the retained files before rebuilding. Some fitting commands replace exports.

| Private reviews and search | Reproduce |
| --- | --- |
| [Full games with Maia and the short-clock model](v62-experiments.md) | [Browser replays and scoring](v62-reproduction.md) |
| [How evaluator and depth affect grades](depth11.md) | [Matched searches and disputed moves](depth11-reproduction.md) |
| [Maia-3 predictions and warnings on November games](candidate.md) | [Private build, replay and verification](candidate-reproduction.md) |
| [December move predictions and smaller Maia-3 models](extension.md) | [Original files and new runs](extension-reproduction.md) |
| [Warnings and clock adjustments on October games](october-check.md) | [Starting clocks and sample checks](october-check.md#reproduction) |

| Opening forecasts | Reproduce |
| --- | --- |
| [Opening choice, familiarity and time spent](openings.md) | [Sampling and scoring](openings.md#reproduction) |
| [Artificial jumps when a line ends](opening-continuity.md) | [Transitions](opening-continuity.md#reproduction) |
| [Small gains over complete games](opening-games.md) | [Full replays](opening-games.md#reproduction) |
| [Losses in very short games](opening-short.md) | [Short games and mate threats](opening-short.md#reproduction) |
| [Missed defenses and the failed combined correction](opening-tactics.md) | [Replies and candidate checks](opening-tactics.md#reproduction) |

[The nine follow-up experiments](next.md) share a [setup and offline checks](next-reproduction.md).
Use the individual guides for separate samples.

| Follow-up question | Reproduce |
| --- | --- |
| [Which move will a player choose?](next-policy.md) | [Networks and prediction checks](next-policy-reproduction.md) |
| [How much do the last seconds matter?](next-clocks.md) | [Scores and clocks](next-reproduction.md#scores-and-clocks) |
| [Which won endgames slip away?](next-endgame.md) | [Tablebase inputs](next-endgame.md#reproduce) |
| [Can we predict tempting mistakes?](next-decisions.md) | [Warning fits](next-reproduction.md#human-choices-and-mistakes) |
| [Why did uniform search beat adaptive search?](next-adaptive.md) | [Search pilot](next-adaptive.md#reproduce-the-pilot) |
| [Do extra replies or board features help?](next-outcomes.md) | [Reply searches](next-reproduction.md#human-choices-and-mistakes) and [board model](next-reproduction.md#scores-and-clocks) |
| [Do scores transfer to Chess.com, and does player history help?](next-chesscom.md) | [Original archives and scoring](next-reproduction.md#chesscom) |

## Earlier models and decisions

| Score model | Reproduce |
| --- | --- |
| [v6.1](v61-experiments.md) | [Classical refit and human choices](v61-reproduction.md) |
| [v6](v6-experiments.md) | [Score and mistake fits](v6-reproduction.md) |
| [v5](v5-experiments.md) | [Monthly comparisons](v5-reproduction.md) |
| [v4](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md) | [Tree export and reference cases](../research/scripts/generate_v4_goldens.py) |

[Architecture](architecture.md) covers the packages and data flow.
The [decision records](decisions/README.md) and [December review](december-review.md)
explain which findings changed the app. Read [ADR 022](decisions/022-eval-alignment-defect.md)
before interpreting early accuracy numbers.

### Move selection

The [original design](design.md) proposed a move selector. The
[investigation](research-closure.md) explains why the app grades played moves.
Read [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md)
before using the trap results. Two studies mistook Maia's ranking for
Stockfish's. The [commands and inputs](../research/scripts/move_selection/)
cover the original experiments. The [v5 study](v5-experiments.md#human-moves)
later tested how well Maia could predict mistakes.
