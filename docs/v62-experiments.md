# Swindlefish browser trials

Use full Maia for private reviews when the goal is to predict a human
move. The compact predictor is a useful option for a smaller build.
Both can show likely moves in **Why?**. For Lichess games, try the
new timeout model with v6.1. Keep these options off by default.
The whole-game test could not pick a winner between v6 and v6.1
for expected points.

[App settings](../app/README.md#predicting-moves-and-timeouts) ·
[Study plan](v62-protocol.md) · [Aggregate measurements](v62-replay.json) ·
[Reproduction](v62-reproduction.md)

## What people played

I ran 128 complete November games through the app in Chromium. The
reviewed player faced 4,157 decisions after excluding the starting
board and forced moves. Each model ranked the same moves from
Stockfish 16 at depth 12 with classical evaluation. The two new
predictors ran in the browser. The v6 reference uses the existing
Python policy on the recorded searches. Its mistake estimates matched
the original browser estimates within 0.000000001.

| Ranking | First choice matched | Top three included played move | Move log loss |
| --- | ---: | ---: | ---: |
| Stockfish search order | 34.28% | 61.68% | N/A |
| Original v6 policy | 39.76% | 66.90% | 1.88554 |
| Compact | 41.26% | 70.15% | 1.77520 |
| Full Maia | **46.38%** | **76.31%** | **1.55682** |

Full Maia picked 1,928 moves correctly. That is 213 more than the
compact predictor and 275 more than the original policy. Its advantage
over compact was 5.12 percentage points for the first choice, with a
95% interval of 3.65 to 6.60 points. For the top three, the gain was
6.16 points with an interval of 4.88 to 7.44. Compact also beat the
original on both measures. Its first-choice gain was 1.49 points,
with an interval of 0.12 to 2.86.

The advantage extended beyond the opening. Full Maia beat compact
by 3.93 points through move 10, 5.39 points on moves 11 through 30
and 6.04 points thereafter. The 241 decisions with under ten seconds
left gave a less certain estimate of 4.98 points, with an interval
of −0.90 to +10.86. These breakdowns are exploratory.

Players chose a move outside the search 152 times. Those count as
misses in both hit rates. Move log loss measures the probability of
the played move among the 4,005 decisions where the search included
it. The app labels the percentages as conditional on the searched
moves. A separate check let Lc0 rank every legal move with Maia.
The search omitted Maia's first choice 83 times. It would have
picked the human move in 18 of those cases. Across all decisions,
unrestricted Lc0 reached 46.38% first and 76.69% top three. Expanding
the search alone looks unlikely to close the gap between the models.

### Mistake predictions

A separate model estimates the probability of losing more than five
points on a 100-point engine scale. It uses the position, clocks,
ratings and the candidate probabilities. Each policy has its own
frozen risk model. A separate native NNUE search judges the move.
Lower loss is better.

| Predictor | Mistake log loss, depth 10 | Brier score, depth 10 | Mistake log loss, depth 12 |
| --- | ---: | ---: | ---: |
| Original | 0.48109 | 0.15750 | 0.46795 |
| Compact | 0.47832 | 0.15617 | 0.46553 |
| Full Maia | **0.46643** | **0.15183** | **0.45450** |

The depth-10 judge marked 979 mistakes. The extra depth-12 check
marked 922. They disagreed on 377 decisions, about 9%. Maia improved
on the original at both depths. At depth 10 the paired change in
log loss was −0.01466 [−0.02130, −0.00802]. At depth 12 it was
−0.01345 [−0.01956, −0.00734]. Compact's change at depth 10 was
−0.00276 [−0.00661, +0.00108]. The evidence for compact is stronger
for ranking moves than for estimating mistake risk.

The [compact model](v62-human.md) needs about 54 kB of compressed
weights and risk data. [Full Maia](v62-maia.md) needs about 5.4 MB
for the first rating band and runtime. The worker loads one band at
a time. The private build contains all nine. Neither the standard
build nor the compact version bundles the Maia networks. On an
unavailable worker the app can fall back to the original mistake
estimate. The model predicts choices a person might make. This
experiment gives no evidence that playing those moves improves results.

## The final seconds

The [clock study](v62-clock.md) used a separate set of 24,000 November
games. Old v6.1 trees treated zero and one displayed second alike when
other inputs stayed fixed. In the data, players flagged before moving on 54.22% of turns with
zero displayed seconds, versus 27.84% of turns with one second. Distinguishing those readings and using recent pace accounted
for much of the gain.

Among 20,794 turns below three seconds, including unplayed turns that
ended on time, the observed flag rate was 24.61%. The new model
predicted 24.73% on average. Timeout Brier score fell 22.5%, from
0.16295 to 0.12629. The depth-12 live score log loss improved from
0.32094 to 0.31642. The largest live score calibration gap across ten
groups rose from 2.69 to 3.09 percentage points. This matters for a
release decision even though the average loss improved. Across
all 1,549,375 turns the loss change was only −0.000061.

In the browser replays, the option changed flag risk on all 84
played turns below three seconds and nowhere else. Both move
predictors agreed on the live forecasts. All 8,507 move costs and
pre-move grading scores matched the baseline exactly. We cannot use
those 84 played turns to evaluate timeout accuracy because the replay
omits the final unplayed turn.

## Whole-game forecasts

The [earlier study](v61-experiments.md) found a v6.1 advantage with
single-line classical evaluations. This trial used complete sequences
and the actual search widths of the review app. I took 16 games from
each of eight fresh parts of the November windows, keeping short games
and games with analysis. None overlapped the 6,000 earlier November
games or the clock study. A hash selected White for review 56 times
and Black 72 times.

Each of the 128 games has equal weight in the primary comparison.
The other columns give each of the 8,379 played turns after the
starting board equal weight. Expected points count draws as half.
The last column shows the largest gap between predicted and observed
scores in ten groups ordered by prediction.

| Curve | Log loss per game | Log loss per turn | Brier per turn | Worst gap per turn |
| --- | ---: | ---: | ---: | ---: |
| v2 | 0.61821 | 0.60411 | 0.19618 | 10.67 points |
| v4 | 0.59700 | 0.58391 | 0.18855 | 9.20 points |
| v6 | **0.57392** | 0.56520 | **0.18081** | **6.35 points** |
| v6.1 | 0.57619 | **0.56483** | 0.18099 | 8.17 points |

V6.1 minus v6 was +0.00227 [−0.00834, +0.01288] per game. V6.1
improved 69 games and four of eight windows. Omitting any one game
left a small advantage for v6, between 0.00053 and 0.00378. Weighting
by turns instead changed the sign to −0.00038 [−0.01415, +0.01340].
Neither weighting establishes a winner. V6.1 beat v2 by 0.04202
[0.01556, 0.06848] per game. Its advantage over v4 was less certain.

The reviewed player had 4,194 turns with up to 20 candidates. The
paired v6.1 change there was −0.00102 [−0.01472, +0.01267].
The opponent had 4,185 single-line turns. The change there was
+0.00027 [−0.01477, +0.01531]. Different players and positions
contribute to those groups, so their difference cannot measure the
causal effect of search width.

### What changes while a review runs

Twelve games had Lichess evaluations ready before the first local
search. On their 652 scored turns the final v6.1 prediction differed
from the initial estimate by 4.46 points on average in absolute
terms. On 221 turns it shifted by more than five points. After two
searches the count was still 221. Across the 4,316 scored turns
visible at the halfway mark in 127 games, 143 still moved by more
than five points. Most untagged games had no scored turns visible at
the earlier checkpoints. The groups at each stage differ.

This makes a case for marking early estimates as provisional. It
doesn't establish that every change improved accuracy. On those
twelve games, finishing the review changed log loss by −0.03271
[−0.10614, +0.04071].

### NNUE and runtime

The NNUE run repeated the first two games per window. Across 1,126
matching turns with v6, switching evaluators changed log loss by
−0.00924 [−0.04589, +0.02741]. With v6.1 it changed by −0.00447
[−0.04325, +0.03430]. Sixteen games are enough to test the review
path and too few to overturn the earlier, larger NNUE comparison.

The classical run used eight single-threaded workers for four games
at once. It finished in 27.6 minutes. Median time per game was 49.4
seconds. The NNUE run used two workers for one game at a time and
finished in 24.2 minutes, with a median of 81.9 seconds per game.
These timings include repeated openings and cache hits. Other searches
and labeling jobs ran concurrently. Replaying the cached classical
searches took a median of 260 ms per game with compact and 352 ms
with Maia. Those figures include repeated review assembly and exclude
rendering and network transfer.

I then stopped the other study jobs and measured a single search at
a time on 24 October positions. Each board had one single-line and
one wider search at each setting. The [timings](v62-latency.json)
exclude startup and use the same boards in each column.

| Median per search | Classical depth 12 | NNUE depth 12 | NNUE depth 11 |
| --- | ---: | ---: | ---: |
| One move | 0.352 s | 0.457 s | 0.378 s |
| Up to 20 moves | 3.824 s | 5.172 s | 4.022 s |

The browser matched native Stockfish 16 on all 144 searches,
including rank, move, score type and score for 1,380 candidates.
At depth 12, NNUE added 1.35 seconds to the median wide search.
NNUE at depth 11 cost only 0.20 seconds more than classical at
depth 12. It deserves a larger trial with full game histories
before changing the app's depth. These boards also appeared in the
[earlier benchmark](v61-nnue.md).

## What remains uncertain

The 95% intervals pair predictions and cluster turns by game.
Repeated players, eight archive windows and testing several alternatives
add uncertainty. The study used desktop Chromium and local assets.
It does not establish phone performance, public download costs or
transfer to Chess.com. No December data entered the follow-up.
I would keep the existing December checks intact and freeze any new
comparisons separately before the first read of that month.
