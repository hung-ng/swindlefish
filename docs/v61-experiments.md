# Swindlefish v6.1

**Use v6.1 for experimental classical reviews and v6 for NNUE. Keep
the published default at v2.** On fresh November games the classical
refit improved the main expected-score forecast. The advantage was
smaller on long games, and the 20-line WebAssembly check could not
distinguish the two models. With NNUE, v6 was better.

The most useful next experiment is a larger test that replays **what
the player sees in the app**. Use complete sequences from the browser
worker, including earlier evaluations, the Lichess annotations that
appear before search finishes, and the switch from one line to 20.
Measure latency on an idle machine and keep December reserved for the
existing independent checks. I would spend the next search budget there
before increasing the training set again.

[Study plan](v61-protocol.md) · [Frozen weights and checksums](v61-freeze.json) ·
[Results](v61-results.json) · [Reproduction](v61-reproduction.md)

## Choosing and checking the forecast

Swindlefish estimates expected points for the player to move. A win
earns one point and a draw earns half. A forecast of 0.70 can be
consistent with several combinations of win, draw and loss probabilities.
Lower log loss is better. The main comparison gives each sampled
played position equal weight. The calibration check groups positions by
predicted score and reports the largest gap between the average forecast
and outcome in ten groups, in percentage points.

January through August supplied training games, September supplied
calibration and October chose among nine candidates. The winner trained
on 512,000 games with up to four positions each. Its calibration used a
second adjustment for short clocks and extreme forecasts, then adapted
the weights to deeper searches. It won October with mean loss 0.57648
across depths 6 and 12. Its worst depth-12 calibration gap was **5.14
points** in October, above the three-point release threshold.

The November sample excluded all 2,000 games in the earlier November
study. We froze the October winner before evaluating it. Each deeper
comparison uses a subset of the same 4,000 games. The first three rows
use native Stockfish 16 single-line evaluations and identical boards,
histories and outcomes within each row.

| November search | Games | Played positions | v4 loss | v5 loss | v6 loss | v6.1 loss | Worst gap, v6 → v6.1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Classical depth 12, primary | 1,600 | 12,721 | 0.59220 | 0.58478 | 0.57668 | **0.57342** | 3.26 → 1.60 |
| Classical depth 6 | 4,000 | 31,816 | 0.59005 | 0.57778 | 0.56994 | **0.56542** | 4.32 → 2.40 |
| NNUE depth 12 | 800 | 6,375 | 0.58521 | 0.57806 | **0.57323** | 0.57996 | 4.91 → 7.75 |

On the primary sample, v6.1 minus v6 was **−0.00327** with an
approximate 95% interval of [−0.00635, −0.00018]. V6.1 improved six
of the eight archive windows. The depth-6 change was −0.00452
[−0.00640, −0.00265] and all eight windows improved. At depth 12
with NNUE, the sign reversed to +0.00672 [+0.00188, +0.01157].

Weighting each observation by the number of turns it represents
gives long games more influence. The primary improvement then shrank
to −0.00092 [−0.00512, +0.00329]. For live forecasts, which also
include the final unplayed turn after a timeout, it was −0.00092
[−0.00508, +0.00324]. The earlier Chess.com transfer set of 480 games
was effectively tied at 0.56896 for v6 and 0.56902 for v6.1. Those
games had already been used for evaluation.

Intervals use paired differences clustered by game. Training variation,
recurring players, the small number of time windows and multiple
exploratory comparisons add uncertainty. Differences across nested
samples are not independent confirmations.

## What caused the gain

The clearest evidence favors fitting with the evaluator that will run
in the app. Here each row changes one aspect of training or calibration.
The changes in loss are relative to the first option named in that row.

| Comparison | Classical depth 6 | Classical depth 12 | 95% interval at depth 12 |
| --- | ---: | ---: | ---: |
| Frozen v6 → same trees recalibrated on classical games | −0.00153 | −0.00056 | [−0.00202, +0.00090] |
| Recalibrated v6 → refit trees on the same 256,000 games | −0.00380 | −0.00251 | [−0.00559, +0.00057] |
| 256,000 → 512,000 games, four positions per game | +0.00002 | −0.00082 | [−0.00208, +0.00044] |
| 256,000 × eight → 512,000 × four, similar position counts | +0.00034 | −0.00024 | [−0.00151, +0.00103] |
| Standard → clock adjustment on the larger sample | −0.00016 | +0.00008 | [−0.00035, +0.00052] |
| Clock adjustment → depth adaptation | +0.00063 | −0.00004 | [−0.00092, +0.00084] |

The matched refit used 2,040,336 positions. The wider one used
2,044,746, a difference of 0.22%. At depth 12 the matched classical
refit already reached 0.57361. Doubling the games made little difference
at this budget. The tree refit has a clear benefit at depth 6. Its
individual depth-12 interval still includes zero.

On the larger fit, the worst depth-12 calibration gap went from 1.79
to 1.65 to 1.60 points across the three adjustments. At depth 6 those
numbers were 1.47, 1.10 and 2.40. The depth-specific adjustment cost
0.00063 in shallow loss [0.00013, 0.00113]. We kept the October choice
for the whole test.

## What the browser changes

The [Chromium experiment](v61-nnue.md) verified 912 searches and
3,363 ranked moves and scores against native Stockfish. At depth 12,
the median 20-line time rose from 3.73 seconds to 6.83 seconds with
NNUE on this busy Mac mini. The result comes from 48 positions. It
does not measure the time to review a whole game or predict latency
on a phone. The network adds 40,119,326 bytes before compression.

The fair comparison of the two configurations uses the same 800
November games. V6 with NNUE scored 0.57323 and v6.1 with classical
evaluation scored 0.57413. The difference of +0.00089
[−0.00232, +0.00411] leaves the choice unresolved on accuracy. Classical
evaluation has a clear cost advantage on the tested machine.

Two secondary checks approximate different stages of review.

- **Initial Lichess annotations.** On 3,224 positions in 403 tagged
  games, v4 scored 0.55530, v6 scored 0.57701 and v6.1 scored 0.57777.
  V6.1 trailed v4 by 0.02247 [0.00136, 0.04358]. The next section
  explains where the difference came from.
- **After a wider search.** On 640 decisions the current evaluation
  came from the npm single-threaded WebAssembly module under Node.
  The earlier evaluations remained native classical single-line
  searches. V6 scored 0.58909 and v6.1 scored 0.59124, a change of
  +0.00216 [−0.00499, +0.00931]. The same subset already leaned toward
  v6 before the wide search. A full browser replay remains an open test.

The optional build loads the NNUE file, checks the worker's load and
activation messages, separates cached searches by evaluator and selects
the corresponding v6 mistake model. It uses at most two single-threaded
workers. The default build omits the network.

## Why v4 can win on analyzed games

Analysis tags are a retrospective selection effect. In the
[October investigation](v61-failures.md), 40 wide-gap games accounted
for 81% of v6's loss disadvantage on tagged games. In the January to
September comparison that matched game characteristics, 64.6% of
upsets had analysis tags against 11.9% of expected wins.

The same pattern appeared in November. Of 403 tagged games, 36 had a
rating difference above 250. Those games accounted for 0.02160 of
the 0.02247 loss gap between v6.1 and v4 on Lichess annotations.
On the fresh depth-6 searches, the favorite in that group scored
51.4% against a v6.1 forecast of 79.2%. In wide-gap games without
tags, favorites scored 91.6% against a forecast of 84.5%.

Restoring the real rating gap after setting both ratings to their mean
had lowered the favorite's v4 forecast in 64% of October's wide-gap
positions. That behavior happens to help when the sample contains so
many upsets. Keep the rating effect monotone. A future analysis request
is unavailable when the decision is made.

## Confident misses, flags and draws

At classical depth 12 the predicted leader had at least 90% expected
score in 1,500 positions. The average forecast was 94.9% and the
realized score was 95.0%. Of 28 games where such a leader ultimately
lost, 14 ended in an inferred timeout. In the larger depth-6 sample
all eight outright losses by a leader with ten seconds or less at the
sampled decision ended in an inferred timeout. The two samples overlap.
The archive does not establish the exact reason for every time forfeit.

The wider flag model used 33.7 million turns. It predicted a 20.0%
timeout rate on the 1,468 turns with under three seconds in the primary
sample. The observed rate was 22.1%. Its Brier score in that group
worsened from 0.1511 to 0.1532. Improving the final seconds looks more
promising than softening every confident forecast.

Draws occurred on 2.64% of sampled played positions. V6 predicted 3.97%
and v6.1 predicted 3.51%. Three-outcome log loss improved from 0.66303
to 0.65920. Expected points, draw probabilities and flag probabilities
need separate checks.

## Predicting a person's move

The [Maia study](https://arxiv.org/abs/2006.01855) motivates comparing
against a model trained to imitate players at different ratings.
The [new compact policy](v61-policy.md) learns a distribution over the
candidate moves together. It uses tactical features, the position,
both clocks, ratings and an auxiliary network trained on 128,000 games.
A separate frequency table covers 240,640 games. It runs
offline. The following November test uses one decision in each of
640 games. The search included the played move 608 times. Top-one and
top-three rates count all 640 decisions. Move loss conditions on the
608 covered decisions.

| Policy | First choice | Top three | Move loss | Mistake loss |
| --- | ---: | ---: | ---: | ---: |
| v6 compact | 40.8% | 65.5% | 1.8451 | 0.4941 |
| New compact | 42.2% | 68.6% | 1.7698 | 0.4868 |
| Full Maia | 45.8% | 73.3% | 1.5640 | 0.4716 |

The new model put the actual move in its top three 20 more times.
The gain was 3.13 percentage points [0.33, 5.92]. The change in move
loss was −0.0753 [−0.1190, −0.0316]. First-choice accuracy improved
by 1.41 points [−1.58, +4.39]. The interval includes zero.

The mistake label requires a drop above five percentage points on the
engine-derived scale, judged independently with NNUE at depth 10.
The new compact model improved mistake loss by 0.00729, with a signed
change of −0.00729 [−0.01726, +0.00268]. AUC rose from 0.750 to
0.760. Full Maia improved loss by 0.02251 [0.00756, 0.03745] over
v6 compact. It remains the stronger research reference. The compact
model's move gain is clearer than its benefit for the app's mistake
estimate, so the app keeps the existing risk models.

## Does difficulty for both players improve the forecast?

[Anderson, Kleinberg and Mullainathan](https://arxiv.org/abs/1606.04956)
found that the difficulty of a chess decision can explain errors beyond
the player's skill and time. We tested whether this information helps
the game forecast. One search supplied candidates before the move.
A second search evaluated the opponent's reply after Stockfish's first
choice. We assumed the move took no time and credited the increment.
The model never saw what the player actually chose.

On 1,200 fresh decisions with depth-7 candidate searches, the original
v6.1 forecast scored 0.59622. Adding both sides' estimated difficulty
gave 0.59771 with v6 compact, 0.59758 with the new policy and 0.59726
with Maia. Compared with a control using summaries of both searches,
the new policy changed loss by −0.00025 [−0.00085, +0.00036].
Adding the reply to the mover-only model changed it by −0.00002
[−0.00041, +0.00036].

The 640-game subset used depth-12 WebAssembly candidates for the
current decision and a depth-7 reply. The underlying score stayed
on single-line evaluations. The new two-sided fit changed loss against
the original by −0.00048 [−0.00349, +0.00254]. The extra reply search
has no demonstrated payoff here. Keep difficulty separate from grades.
An average over likely human moves would answer a different question
from the single best line tested here.

## Verification

The uncommitted working tree on `5c2808b` included the earlier v5
and v6 research. I checked the fingerprints against the v6 freeze,
verified the training and test rosters, and checked the same boards,
results and sampling weights across all three November panels. The
earlier October and Chess.com v6 baselines reproduced. The [app
tests](../app/src/model/forecastV61.test.ts) match Python on 64
decisions across eight anonymized games. The [NNUE risk
tests](../app/src/model/mistakeNNUE.test.ts) cover the same positions.

All 590 Python tests and 729 app tests passed. Ruff checks and
`git diff --check` passed. The default, v6.1 classical and v6 NNUE
production builds passed with Vite's large-chunk warning. Only the
NNUE build emitted a network file. Its digest matched the network used
in the benchmark. A separate Chromium check exercised the app's
worker twice from the starting position. Both searches produced e4
at +0.40. The [reproduction guide](v61-reproduction.md) lists commands.
