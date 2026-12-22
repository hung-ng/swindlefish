# Opening calibration over complete 3+0 games

**Advance the correction to a separate release test for 3+0.** The
opening gain survived when we counted the entire game. The change
after leaving the opening list is still uncertain. Short games also
raise a concern. The [short-game analysis](opening-short.md) traces
the loss to very early finishes. Keep the December comparison and
the app unchanged.

## What this checks

The [earlier study](opening-continuity.md) found that an opening
correction improved forecasts on familiar lines. It also found a problem
when the line ended. Switching straight back to v6.1 could reverse the
direction of a live update. Returning gradually fixed the jumps but left
an open question about accuracy on the following moves.

This study keeps the fitted parameters and return rule fixed. It uses
fresh November 2026 games from the [Lichess archive](https://database.lichess.org/).
The [protocol](opening-games-protocol.md) fixed the sample and
decision rule before scoring. A win is worth one point, a draw half and a
loss zero. Negative changes in log loss favor the correction.

## Results

We summed the change in log loss over the live positions in each
game. The table shows the change in prediction error per 1,000 games,
with approximate 95% intervals. The primary estimate uses all 81,520
openings. Both columns use the same 10,309 games after the opening.

| Positions | Primary estimate | Complete games only |
|---|---:|---:|
| In the opening list | −2.04 [−2.53, −1.55] | −2.26 [−3.53, −0.99] |
| After leaving the list | −0.28 [−0.97, +0.40] | −0.28 [−0.96, +0.40] |
| Whole game | −2.32 [−3.22, −1.42] | −2.54 [−4.33, −0.76] |

About 88% of the estimated gain came from the opening itself. The
primary estimate improved in 26 of 32 windows. The direct estimate
improved in 21. Leaving out any one window, game or player kept both
estimates below zero. The primary change per live position was small.
Mean log loss fell by 0.0000338 and mean squared error by 0.0000166.

### Why game length matters

The primary comparison counts each live position once in expectation.
Another way to judge the model is to average the changes within each
game first. That gives the first move in a ten-position game ten times
the weight of the first move in a hundred-position game. On this
measure the primary estimate was +5.9 millionths of log loss, with
an interval of −15.4 to +27.2. The complete games alone gave +7.3
millionths, with an interval of −36.2 to +50.8.

We broke down the primary estimate by length to understand the difference.
The last column gives each game equal weight and reports millionths of
log loss per position.

| Live positions | Games | Summed change per 1,000 games | Mean within each game, then across games |
|---|---:|---:|---:|
| Under 40 | 14,177 | +1.45 [−0.73, +3.63] | +184.2 [+84.9, +283.5] |
| 40 to 79 | 40,631 | −1.99 [−3.26, −0.72] | −23.4 [−46.3, −0.6] |
| 80 or more | 26,712 | −4.82 [−6.56, −3.09] | −44.1 [−61.5, −26.8] |

The shortest games account for the reversal in the point estimate.
We saw the same pattern in the complete games, with wider intervals.
The complete-game estimates of summed loss also favored the correction
in both review colors, all three rating groups and both termination
groups. Several of those intervals include zero.

We only learn a game's length after it ends, so the model cannot use
length to decide when to switch on. A separate test on a later month
should check short games and both weighting rules before release.
This study covers only rated Lichess 3+0 in November 2026.

## What changes on the board

Of 708,077 live positions in the complete games, 57,491 had a different
forecast. The difference reached one practical point on 11,826 positions,
or 1.67%. It never exceeded two points. Across all positions the mean
absolute difference was 0.052 points.

In the 344,426 opening positions across the larger sample, the number
of changes over five points fell from 5,141 to 3,092. The correction
never amplified or reversed a change or introduced a new swing over
five points, even during the gradual return. Switching straight back
to v6.1 on the first move outside the list would have introduced 101
such swings and reversed 1,314 changes. The correction only applies
to live forecasts. Move grades still use the fixed-clock comparison.

Of the 10,236 games that left the list with a live position remaining,
6,629 still had a different score on the first move outside it. The
median duration was one more half-move, the 95th percentile was five
and the longest was 16. In 26 cases the game ended before the forecasts
agreed. We counted those differences. The last return we needed to
check was at half-move 23, inside the previous study's cutoff of 24.

## How the games count

The 32 archive windows contained 81,520 eligible 3+0 games. Each game
started from the standard position with three minutes on both clocks.
We excluded bots, missing ratings, incomplete clocks and games where
time increased without an increment. We checked for overlap with the
earlier opening samples and the November grading study.

The primary estimate uses every eligible opening. We followed one game
in eight beyond the opening list, selected by a separate digit of the
site hash from the one that assigns review color. Those games represent
the full sample after departure, so each of their later differences
counts eight times. The direct estimate uses just those same complete
games with no sampling weights. The estimates share data.

The [results](opening-games.json) give each estimate followed by the
lower and upper bounds of its approximate 95% interval. We used the
largest standard error across games, archive windows and shared players.
The player estimate accounts for both colors and for rematches.
The rating, color, length and termination splits are exploratory.

We checked the legality of every move in all 10,309 selected games,
including the last move. They supplied 708,077 live positions after the
first move and before the final move. The longest supplied 445. The
previous test stopped after 24 half-moves.

For a game with no match, the two forecasts are identical throughout.
When an opening ends, the algorithm targets v6.1 and limits the next
score change to the same direction and between half and all of the
original change. Once the forecasts agree, the remaining differences
are exactly zero. The scorer includes these turns in the denominators
without rerunning Stockfish on identical forecasts. A game that ends
before convergence contributes every live difference until it ends.

The complete games supplied 43,781 opening positions and 27,046
positions on the way back to v6.1. The remaining 637,250 had zero
difference. To check this shortcut, we ran independent Stockfish
searches and full app reviews on eight games selected in advance.
All 46 positions covered by both methods agreed within 10⁻¹².
All 517 remaining live positions had zero correction at that tolerance.

## Reproduction

Run from the repository root. Use the [opening study setup](openings.md#reproduction)
and the [continuity study](opening-continuity.md#reproduction) through
the final sample. The optional complete-game diagnostic is unnecessary.
The first Python command fetches the eight November windows used for
the grading roster if they are missing. The new sample reads about
320 MB from the archive. The search stage caches native Stockfish
searches by board and width. The score stage runs a separate full
review of eight games and writes the [aggregate results](opening-games.json).

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=3
python -c 'from sample_v61 import collect, MONTH; collect(MONTH)'
python research/scripts/openings/opening_sample.py complete
python research/scripts/openings/opening_games.py search --workers 7
python research/scripts/openings/opening_games.py score
python -m pytest research/tests/test_opening_games.py research/tests/test_openings.py
```

By default both stages require the selection checksum in the protocol.
It covers the Stockfish executable and the October fit. If you use a
different build, follow the [independent run instructions](openings.md#reproduction)
starting with a clean checkout. That run checks the local checksum
saved by `opening_continuity.py develop` and still requires the same
method to win the selection.

Game records, hashed identifiers, engine searches and fitted parameters
stay under `data/`. The study does not read the December grading sample,
modify the public app or change move grades.
