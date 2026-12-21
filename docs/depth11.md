# How search depth affects a Swindlefish review

Keep classical Stockfish at depth 12 for the private trial. If you
want NNUE, use depth 12 for grading and try depth 11 for a quicker
first pass. Dropping one level saved time within NNUE. The two
depths gave similar average forecasts, yet they disagreed about
whether to call 118 moves mistakes. A deeper search sided with
depth 12 more often.

[Study plan](depth11-protocol.md) · [Results](depth11-results.json) ·
[Reproduction](depth11-reproduction.md) ·
[Trial settings](../app/README.md#predicting-moves-and-timeouts)

## Correction for final positions

The [original replay](depth11-results.json) let the model estimate
the score after checkmate and board draws. The [December 21 audit](depth11-endings.json)
recomputed every grade on the same 256 games. It changed only final
moves. It removed one of the original 119 disputed calls and left
all 16,097 pre-move forecasts unchanged at each setting. The grade
counts below include the correction.

## What changed for the player

The private trial uses v6.1 to estimate how much a move costs in
expected points. Across 8,042 reviewed turns after the first move,
switching NNUE from depth 12 to 11 changed Stockfish's first choice
2,076 times. The app changed 1,344 grades. Of those, 903 simply
switched between best and good.

The average absolute change in cost was 0.71 percentage points.
It exceeded five points on 81 moves. The number of narrow wins
barely moved, from 332 to 333, yet 16 moves lost that badge and
17 gained it. Switching both the evaluator and depth had a larger
effect. Classical depth 12 and NNUE depth 11 differed on 2,701
grades and disagreed on 360 mistake calls.

### A closer look at the 118 disputed calls

The app calls a move a mistake or worse when it costs more than
ten percentage points. The two NNUE depths fell on opposite sides
of that cutoff for 118 moves in 82 games, or 1.47% of reviewed turns.

After seeing this result I [checked those moves at depth 14](depth11-threshold.json).
I replaced the searches immediately before and after each move and
recomputed its cost twice, once with each original history. Both
histories agreed with depth 12 on 74 calls and depth 11 on 42.
On the other two moves, earlier evaluations still changed the call.

This check covers only disagreements and uses the same Stockfish
network at all depths. It tells us which calls tend to survive a
deeper search. It cannot establish the true error rate.

## Predicting the game result

The primary test held the v6 model fixed and changed only NNUE
depth. Each game counted equally. Log loss rewards forecasts that
put more weight on the eventual result, counting a draw as half
a point. Lower is better. The intervals account for repeated turns
within a game.

| Model and search | Reference loss | Depth 11 loss | Paired change | 95% interval |
| --- | ---: | ---: | ---: | ---: |
| v6, NNUE 12 to NNUE 11 | 0.541292 | 0.541186 | −0.000106 | −0.000675 to +0.000462 |
| v6.1, NNUE 12 to NNUE 11 | 0.542241 | 0.541896 | −0.000345 | −0.000977 to +0.000287 |
| v6.1, classical 12 to NNUE 11 | 0.542381 | 0.541896 | −0.000485 | −0.008738 to +0.007768 |

Depth 11 improved the v6 result in 132 of 256 games and six of eight
November windows. The average absolute forecast change was 0.64
percentage points. On 117 of 16,097 turns it exceeded five points.
The study set no equivalence margin. The results leave room for a
small gain or loss at depth 11.

Giving each turn equal weight changed the v6 loss by −0.000455
with a 95% interval of −0.001132 to +0.000222. The largest gap
between predicted and observed scores across ten equal groups
fell from 4.69 to 4.61 percentage points. The loss change was
−0.000619 for the reviewed side, where Stockfish searched up to
20 moves, and −0.000291 for the opponent, where it searched one.

The choice of reference matters. With v6, NNUE 11 beat classical
12 by 0.009267 per game, with a 95% interval of 0.002252 to
0.016282 in its favor. Against the private trial's classical v6.1,
the gain shrank to 0.001185 and the interval crossed zero.
Keeping v6.1 on both sides and weighting turns equally even favored
classical by 0.006152, also with an interval crossing zero. These
secondary comparisons give little reason to change the trial default.

### Checking the classical grading build

After choosing classical depth 12, I compared the four forecasts
saved on each turn. This is a follow-up on the same 256 November
games. It gives us a way to choose the next test without using December.

| Model | Log loss per game | Largest calibration gap across ten groups of turns |
| --- | ---: | ---: |
| Published v2 | 0.58342 | 12.50 points |
| v4 | 0.56483 | 6.09 points |
| v6 | 0.55045 | 4.70 points |
| Trial v6.1 | 0.54238 | 3.67 points |

V6.1 reduced loss by 0.04104 per game against v2, with a paired
95% interval of 0.02020 to 0.06189. It also beat the Lichess
formula on the 5,951 turns where their forecasts differed by at
least ten percentage points. It beat the project's historical WDL
proxy on 7,173 qualifying turns. That proxy fixes material at 58.
It differs from the ply-dependent formula in Stockfish 16.

The largest v6.1 gap came from 1,609 turns where the player to move
could expect 65.84 points per 100 according to the model. Those players
scored 69.52. The gap exceeds the project's three-point target.
Many turns share a game result. A larger sample of complete games
would tell us whether that gap persists. The [earlier 128-game
test](v62-experiments.md#whole-game-forecasts) also found a larger
gap than the target, but it could not distinguish v6.1 from v6 on
average loss.

The [follow-up study](grading.md) tested the actual grading settings
on 2,000 more November games. It has a [separate December check](grading-december.md)
for v6.1 with the app's mix of single-line and 20-line searches.
The [earlier checks](v6-reproduction.md) cover older models.

## Predicting human moves

[Full Maia](v62-maia.md) ranked the moves each search returned.
The 7,971 decisions exclude the starting position and forced moves.
A human move outside the list counts as a miss. Coverage measures
how often the list contained the played move.

| Stockfish search | Maia first choice | In Maia's top three | Coverage | Mistake risk log loss |
| --- | ---: | ---: | ---: | ---: |
| Classical 12 | 3,816 / 47.87% | 6,016 / 75.47% | 96.00% | 0.47452 |
| NNUE 12 | 3,824 / 47.97% | 6,021 / 75.54% | 96.00% | 0.44966 |
| NNUE 11 | 3,818 / 47.90% | 6,016 / 75.47% | 95.89% | 0.44661 |

Maia changed its first choice only 42 times between NNUE depths.
Depth 11 got six fewer moves right, a difference of −0.075
percentage points with a 95% interval of −0.195 to +0.045.
All three searches included the played move on 7,554 decisions.
Move log loss on those decisions ranged from 1.5124 to 1.5126.

The pre-move risk model predicts a separate event. A depth-10 NNUE
judge marked 1,920 moves that lost more than five points on the
engine scale. Depth 11 changed risk log loss by −0.00306 against
NNUE 12, with a 95% interval of −0.00719 to +0.00108. Against
classical 12 the change was −0.02791, with an interval of −0.03407
to −0.02176. The risk models differ by evaluator and the judge
shares NNUE's network. Either could contribute to that advantage.

## What the speed measurements cover

In the [earlier browser test](v62-latency.json), searches for up to
20 moves took a median 3.82 seconds on classical 12, 5.17 on NNUE
12 and 4.02 on NNUE 11 across the same 24 boards. Depth 11 cut
the NNUE median by 22%. Classical still finished sooner and avoids
a 40 MB download.

The new experiment timed native searches separately. Median summed
search time per game was 13.22 seconds for classical 12, 14.94 for
NNUE 12 and 8.94 for NNUE 11. The median paired ratio was 0.583.
Depth 11 finished sooner in 249 of 256 NNUE comparisons. Seven
games ran concurrently. These figures exclude the separate judge
and browser work. Neither timing study measured a whole review on
a player's device.

## Sample and checks

I took 32 new Lichess games from each of eight November windows.
None overlapped the earlier v5, v6.1, browser or clock samples.
I left December untouched. Each setting used a fresh single-threaded
Stockfish 16 search with a 16 MB hash table for every position.
Across 16,353 played moves and 256 final boards that made 49,827
searches. Each replay used its own sequence of evaluations.

Chromium ran all 768 replays with the private app code, the Maia
worker and the [short clock model](v62-clock.md). The browser read
the native search results. Live checks matched all 504 ranked moves
and scores in 48 new browser searches. Native Stockfish also
matched all 1,380 entries in 144 earlier browser searches.

Five games exposed a parser problem with adjacent draw offers and
clock comments. Three games at 0+1 exposed a 180-second fallback
for an initial clock of zero. I fixed both cases and repeated all
three replays from the start. The scorer checked clocks before and
after moves, candidate lists, outcomes and prediction coverage.
All 256 games passed in each setting. This experiment tests search
depth. The [previous trials](v62-experiments.md) measure the separate
effects of Maia and the clock model.
