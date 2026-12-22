# Why the opening correction loses accuracy in short games

**Keep the correction in the separate release test.** The loss in
short games repeated when each game counted equally. The correction
usually lowers White's forecast. That helped in longer games but hurt
in the quick wins for White that get the most weight under this measure.

## Where the loss came from

We divided each game's change in log loss by its number of live
positions, then averaged across games. A forecast in a six-position
game has five times the weight of one in a 30-position game. The
[earlier test](opening-games.md) found higher loss below 40 positions.
The new sample showed the same effect in 24 of 32 archive windows.

Changes below are in millionths of log loss per position. Positive
means the correction did worse than v6.1. The last column weights
each row by its share of short games.

| Live positions | Games | Change with approximate 95% interval | Contribution |
|---|---:|---:|---:|
| 2 to 15 | 3,452 | +1,087 [+796, +1,379] | +133 |
| 16 to 39 | 24,767 | −17 [−79, +45] | −15 |
| All short games | 28,219 | +118 [+56, +180] | +118 |

Squared error also increased, by 53 millionths. The unweighted
one-in-eight check on 3,501 games gave +154 millionths of log loss,
with a wider interval of −9 to +318. It shares games with the main
estimate. When every position counted equally across the sample,
the difference was inconclusive. Summed loss per 1,000 games changed
by −0.63, with an interval of −2.13 to +0.87.

### Quick mates

Queen checkmates on f7 or f2 occurred in 1,020 games, or 3.6% of the
short games. White delivered 683 of them. Those games contributed
+126 millionths. The 337 Black wins offset 29 millionths, leaving
+97, about 82% of the net increase. This is a breakdown of the point
estimate. Removing those games left +22 millionths per remaining
game, with an interval of −39 to +83. We only know the ending in
hindsight, so it cannot tell us which forecasts to change.

White scored 92.4% when White played the last move and 10.7% when
Black did. As the cutoff changes by one half-move, the extra games
disproportionately favor one color. The loss remained positive at
cutoffs of 32, 36, 38 and 39 live positions and when we omitted any
one opening move pair, player, window or game.

We checked legal moves to find the first opportunity for mate in one
while the correction could affect a prediction. None of the supported
opening boards had such a move. The sampled continuations contained
104 opportunities, including missed mates. The player with mate available
scored 99.0% in those positions. The mean forecast for that player fell
from 96.7 to 95.6. Differences at and after the first opportunity
accounted for 5.5 of the 118 millionths overall. In the queen-mate
games, 94% of the net loss occurred before that opportunity.

### Which part of the correction hurt?

The opening itself contributed +82 millionths [+41, +124]. The gradual
return to v6.1 contributed +36 [−4, +75]. This leaves the effect of
the return uncertain.

We removed the adjustment for the exact move sequence while keeping
the adjustment for half-move and search width. On the same opening
positions, the loss contribution rose to +119 millionths. Adding the
line information back recovered 37 millionths [16, 58]. The common
adjustment explains the direction of the loss. The move sequence
partly offsets it.

## What the position tells us

The correction adjusts the live practical score for the move number,
search width and exact opening sequence. It can move the forecast by up
to two points. It lowered White's score on 80.5% of the short-game
opening positions. A forecast of 53 means White expects to score 53
out of 100, counting a draw as half a win.

We compared short and longer games at the same point in the opening.
Each short position needed at least three longer games with the same
moves, review side, clocks through the current move and rating band for
each player. We gave positions in each short game a weight of one divided
by the number of live positions in that game. We used this same mix of
positions when averaging the longer games.

| White's score out of 100 | 50-point rating bands | 100-point rating bands |
|---|---:|---:|
| v6.1 on short games | 53.13 | 53.13 |
| With the correction | 52.64 | 52.63 |
| Actual score in short games | 55.93 | 55.95 |
| Actual score in matched longer games | 51.09 | 51.29 |

With 50-point bands, we matched 66,753 of 120,651 short-game opening
positions. The two groups' mean v6.1 forecasts differed by less than
0.01 points.
Keeping the short-game forecasts fixed and substituting the matched
outcomes turned a loss increase of 472 millionths per matched position
into a decrease of 609. The wider bands covered 79,939 positions and
also reversed the sign. Unmatched positions can behave differently.
This exercise isolates the effect of changing outcomes in the calculation.
It cannot show that ending early causes a particular result.

## Could the model tell in advance?

We checked moves that can lead to a quick attack on f7. We included
all supported games that reached each position, including successful
defenses and games that continued for many moves.

| Visible position | Games | v6.1 | Corrected | Actual White score |
|---|---:|---:|---:|---:|
| White played 2.Bc4 | 6,710 | 54.49 | 53.01 | 51.10 |
| White played 2.Qh5 or 2.Qf3 | 1,325 | 53.41 | 52.33 | 50.38 |
| Bishop and queen both attack f7 after White's third move | 665 | 53.64 | 52.46 | 51.88 |

Log loss improved after 2.Bc4. For the queen moves and the double
attack, the intervals allowed both improvement and harm.

As a separate diagnostic, we trained a logistic regression on 71,355
games from the [previous sample](opening-games.md). It estimated the
chance of a short game after White's second move using the three moves,
the players' average rating, signed and absolute rating differences, and
time spent on that move. No later information entered the predictors.
This model only grouped positions for analysis. It never changed
the forecasts.

We tested on 142,889 new games that reached a supported third half-move.
The model separated short from longer games only modestly, with an area
under the ROC curve of 0.613. The highest and lowest tenths by predicted
risk had short-game rates of 30.3% and 9.7%. The correction improved
the forecast at that move in both groups. Mean log loss fell by 302
and 348 millionths respectively. Future length and predicted risk
gave different answers.

I would keep the current rule for a test on another month. Check both
weighting rules, and flag positions where a mating move is already
available for a separate review. Switching off the adjustment after
2.Bc4 or whenever a quick finish seems likely would discard useful
predictions in this sample.

The [next study](opening-tactics.md) tests whether we can anticipate
missed defenses, adapt the correction to the players or remove it as
soon as a player can give mate.

## Sample and scoring

The [protocol](opening-short-protocol.md) specifies the main comparison.
We used the [same opening correction](opening-continuity.md) on 163,631
rated human 3+0 games from 32 fresh windows of the November 2026
[Lichess archive](https://database.lichess.org/). We checked for overlap
with previous opening samples and the November grading roster. The
135,412 longer games supplied opening controls only.

A live position follows a move and precedes the last played move. We
verified every move and checked the final board for mate in all 28,219
games with fewer than 40 live positions. They supplied 775,083 live
positions. We followed 6,514 games beyond the opening list, including
all 3,452 games with fewer than 16 live positions. We sampled one in
eight of the remaining short games and weighted only their post-opening
differences by eight. Once the forecasts coincide, every later difference
is zero. Games without a supported opening count as zero throughout.
Eight independent full app replays agreed at all 53 compared positions
and confirmed zero differences on the other 118 live positions.

The [aggregate results](opening-short.json) use unscaled natural log
loss. Each interval lists the estimate, lower bound and upper bound.
The approximate 95% intervals use the largest standard error across
games, archive windows and shared players, accounting for rematches.
The main test concerns mean loss within each short game. The splits,
matches and risk check are exploratory. All windows come from one month.

## Reproduction

Follow the [complete-game setup](opening-games.md#reproduction) first.
The additional sample reads about 480 MB. Run from the repository root
in the same environment.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=3
python research/scripts/openings/opening_sample.py short
python research/scripts/openings/opening_short.py search --workers 7
python research/scripts/openings/opening_short.py score
python -m pytest research/tests/test_opening_games.py research/tests/test_openings.py
```

Games and engine searches stay under `data/`. The scripts leave the
app, fixed-clock move grades and December comparison unchanged.
