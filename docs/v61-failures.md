# Why v4 led on analyzed games

**Keep rating differences in the forecast.** Large upsets are much more common in
games with analysis tags. A model can look good on that subset by discounting
the higher-rated player, even when this makes it worse across all games.
Using a game's eventual analysis status to adjust an earlier forecast would
leak information from the future.

## Where the regression came from

I compared the frozen v4, v5 and v6 models on the same 31,898 played positions
from 4,000 October games. Stockfish 16 rescored every position at depth 6 with
NNUE. A tag means the archive already contained an evaluation somewhere in the
game. The comparison uses the fresh searches throughout.

On the 412 tagged games, v4's log loss was 0.57047, v5's was 0.59294 and v6's
was 0.59900. Lower is better. The last column divides each group's total change
in loss by all 3,296 tagged positions, so the contributions add up.

| Tagged games | Games | Mean v6 minus v4 loss | Contribution |
| --- | ---: | ---: | ---: |
| Ratings within 250 | 372 | +0.00599 | +0.00541 |
| Gap above 250, favorite won | 21 | −0.36212 | −0.01846 |
| Gap above 250, underdog won | 19 | +0.90166 | +0.04158 |
| All | 412 | +0.02853 | +0.02853 |

The 40 games with a wide gap account for 81% of the net difference. Within
250 rating points, the approximate 95% interval for the change runs from
−0.00461 to +0.01659. For all tagged games it runs from +0.00372 to +0.05334.
Intervals cluster positions by game. They omit uncertainty from recurring
players, model training and the choice of subgroups.

The effect is especially visible on roughly equal boards. On 120 tagged
positions with a wide rating gap and an evaluation within 100 centipawns of
even, v6 gave the favorite 82.1% of a point on average. The favorite actually
scored 41.7%. On 386 comparable untagged positions, the forecast was 82.8%
and the actual score was 87.3%. Across all tagged games, positions with
either clock at ten seconds or less contributed −0.00035 to the gap.
Time trouble does not explain the tagged regression.

### How the models read ratings

I set both players' ratings to their mean, recomputed v4's logistic input
and compared the scores with the original ratings restored. The board,
clock readings, history and mean skill stayed fixed.

| Gap above 250 | Positions | Average effect on favorite, v4 | Average effect on favorite, v6 |
| --- | ---: | ---: | ---: |
| October, depth 6 NNUE | 1,429 | −4.0 points | +23.2 points |
| October subset, depth 12 classical | 286 | −4.7 points | +22.6 points |

Restoring the rating gap **lowered** the favorite's v4 forecast on 64% of
these positions in both searches. It never lowered the favorite's v6
forecast. With equalized ratings, v6's tagged loss disadvantage fell
from 0.02853 to 0.00425. Its advantage on the 3,588 untagged games also
shrank, from 0.01587 to 0.00250. This checks model sensitivity. It
cannot tell us what the players would have done at another skill level.

The depth-12 subset limits how far this observation generalizes. It had
only 79 tagged games. On the same 800-game subset, the tagged loss
difference was +0.01218 with NNUE and +0.01016 with classical evaluation.
The classical interval was [−0.04332, +0.06363]. Only three of the eleven
wide-gap tagged games were upsets. In those eleven games v6 led overall.

## How the sample changes the apparent value of ratings

I checked the relationship between tags and results separately in the
288,000 games sampled from January through September. The earlier months
served as development data. Of 11,807 games with a rating gap above 250,
favorites averaged 48.1% of a point in the tagged group and 90.5% in
the untagged group. Draws count as half a point.

| Wide-gap games | Share of upsets with tags | Share of favorite wins with tags |
| --- | ---: | ---: |
| All decisive results | 63.0% | 12.3% |
| Excluding inferred timeouts | 62.0% | 14.1% |
| Bullet | 68.7% | 7.4% |
| Blitz | 63.0% | 13.8% |
| Slower | 52.0% | 20.1% |
| Standardized to the same mix | 64.6% | 11.9% |

For the last row I grouped games by month, favorite's color, speed,
rating gap and mean rating. I kept the 411 groups with both an upset
and a favorite win. These covered 10,790 of 11,468 decisive games.
Each group's share of those games weighted both rates. Speed cutoffs
were 180 and 480 seconds using base plus 40 increments. Rating gap
cutoffs were 401 and 601, and mean rating cutoffs were 1400 and 1800.

[V4 learned from games with evaluations](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md).
This selection pattern helps explain the reversal. The data do not say
who requested analysis or why. The [matched-size v6 comparison](v6-experiments.md)
also found that selecting tagged games improved scores on tagged games
while hurting overall performance.

## When a big lead disappears

The predicted leader is whichever side v6 gave more than half a point.
The table uses that player's clock and result, even when the opponent was
about to move. A draw gives each side half a point.

| Positions with at least 90% expected score | Positions | Games | Predicted | Actual | Losses in distinct games |
| --- | ---: | ---: | ---: | ---: | ---: |
| October, depth 6 NNUE | 3,928 | 1,336 | 94.8% | 95.2% | 64 |
| Same, leader at ten seconds or less | 231 | 107 | 94.8% | 89.2% | 9 |
| October subset, depth 12 classical | 684 | 233 | 95.1% | 94.4% | 12 |
| Same, leader at ten seconds or less | 48 | 21 | 94.5% | 86.5% | 2 |

At depth 6 v6 was on the wrong side of 143 positions in 64 games.
Thirty-one of the games ended in an inferred timeout. In the low-clock
subset every outright reversal came from a timeout. The same held at
depth 12. The low-clock estimate is noisy. The 95% interval for average
overprediction at depth 6 spans −0.9 to +12.2 percentage points. A
time-forfeit record can also reflect a disconnect.

When the mover had mate in one and ten seconds or less, only 11 of 28
played the mate. Seven lost the game. With more time, 142 of 189 played
the mate and ten lost. V6 forecast 86.5% in the first group and 96.0%
in the second. The observed scores were 73.2% and 94.4%.

### Three surprises from the classical search

These were v6's three highest scores for a mover who later lost, taking
one example per game. I replayed the moves to check the tactics.

* At 97.6%, White had 486 seconds and could mate with `22.Qg7#`.
  The game ended with `22.Rg2 Qd4#`.
* At 97.5%, White chose `13.Nxe6` with 151 seconds left and missed
  `13.Qf7#`. The game lasted another 57 half-moves.
* At 96.8%, Black checked with `29...Qg3+`. White took the queen
  with `30.Qxg3` and later delivered mate.

The high-confidence forecasts look reasonably calibrated in aggregate.
I would test how the leader's remaining time interacts with the number
of plausible moves that preserve the advantage. Evaluate it on new games
before changing confidence across the board.

## Reproduce

Use the [v6 research environment and cached rows](v6-reproduction.md).
The script writes aggregate diagnostics under `data/v61/failures`. It
includes legal replies for the examples. Actual continuations came from
the corresponding local archive games.

```sh
PYTHONPATH=research:research/scripts python research/scripts/failure_v61.py
python -m pytest research/tests/test_failure_v61.py
```
