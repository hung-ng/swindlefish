# Predicting a timeout inside three seconds

Use the new clock model for the next Lichess v6.1 trial. Keep it
opt-in until the release check. In 24,000 fresh November games it cut
the Brier score for timeouts by 22.5% and improved live forecasts of
the game result. It affected 1.34% of turns. It leaves move grades,
Chess.com, other curves and clocks at three seconds or more unchanged.

The Brier score averages the squared difference between the predicted
probability and the actual outcome, one for a timeout and zero for a
played move. Lower scores are better.

## What v6.1 missed

The smallest threshold on the mover's clock in the v6.1 flag trees is
`seconds <= 1`. With the other inputs fixed, zero and one second always
get the same forecast. The new trees split at 0.5 and 1.5. A displayed
zero still leaves room for a move. In the November games the mover
played on 45.8% of those turns.

| Seconds shown | Turns | Flagged | v6.1 mean | New mean | v6.1 Brier | New Brier |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 3,687 | 54.22% | 34.58% | 54.42% | 0.27361 | 0.18334 |
| 1 | 7,996 | 27.84% | 38.37% | 27.97% | 0.19932 | 0.15971 |
| 2 | 9,111 | 9.80% | 3.63% | 9.88% | 0.08624 | 0.07386 |
| All | 20,794 | 24.61% | 22.47% | 24.73% | 0.16295 | 0.12629 |

The v6.1 averages at zero and one second differ because the other
inputs differ between groups. Recent pace and the position also
matter. At one second, after a move that cost zero displayed seconds
including increment, the next timeout rate was 15.4% outside check
and 33.9% in check. Outside check after a move that cost at least
two seconds, the rate was 49.2%. The new model predicted 15.2%,
33.4% and 50.3% for those three groups. Rounded timestamps cannot
tell us which moves were premoves.

## How the model was selected

We replayed 512,000 January through August games from the two v6.1
training samples. Of 33,661,954 decisions, 460,439 started below
three seconds, including 110,699 flags. We trained on every such
turn with equal weight. No engine evaluation, future move, later
clock, result or analysis tag enters the clock predictor.

The first four September windows supplied 16,000 calibration games.
We fitted a positive slope and a free intercept to each candidate's logits.
The other four windows supplied 13,732 low-clock turns and October
supplied 3,621. We selected the lowest pooled Brier score among
models that also beat v6.1 on pooled log loss. All numbers below
include the three-second boundary rule.

| Inputs | September Brier | October Brier | Pooled Brier | Pooled log loss |
| --- | ---: | ---: | ---: | ---: |
| Frozen v6.1 | 0.15943 | 0.15150 | 0.15778 | 0.50384 |
| Same six inputs, trained under three seconds | 0.13727 | 0.13225 | 0.13622 | 0.41856 |
| Add both ratings and their difference | 0.13673 | 0.13209 | 0.13576 | 0.41746 |
| Ratings and pace | 0.12634 | 0.12417 | 0.12589 | 0.39051 |
| Ratings and board, including attacks | 0.12989 | 0.12780 | 0.12945 | 0.39856 |
| Ratings, pace and board without attack features | 0.12280 | 0.12080 | 0.12238 | 0.38013 |
| All 44 inputs | 0.12173 | 0.12120 | 0.12162 | 0.37763 |
| All inputs, larger trees | 0.12052 | 0.12013 | 0.12044 | 0.37420 |

Most of the gain came from restricting the fit to the final seconds
and adding recent pace. Restricting the fit also changed sampling,
histogram thresholds and calibration, so that comparison cannot
isolate the effect of any one change. The larger model uses 165
boosting rounds with up to 31 leaves per tree. The smaller fits use
95 rounds and 23 leaves. Pace includes each player's last move,
three-move average and count of fast moves in the last five, plus
the mover's clock trend. Board inputs include check, legal moves,
material, time since capture, attacked pieces and king safety.

Giving the mover more time cannot raise the predicted risk. Giving
the opponent more time cannot lower it. These comparisons hold
history fixed. To preserve the first property at the cutoff, the
new risk cannot fall below v6.1's prediction for the same turn
with three seconds left. That floor applied to 1,177 November turns.

## November test

We froze the winning export and the reference hash before reading
the test sample. Each of eight November 2026 windows contributed
3,000 games, valid indices 1,250 through 4,249 inclusive, counting
from zero. The first 1,250 valid games in each window were excluded.
No December games entered this experiment.

Count each decision after White's first move. For a time forfeit,
also count the unplayed last turn when the side to move lost or
drew. Of 1,549,375 turns, 20,794 in 5,705 games qualified. There
were 4,973 losses on time and 145 draws on time. All 145 draws
matched insufficient opposing material. This label comes from the
recorded termination and result. It cannot distinguish disconnects
from other reasons a player ran out of time.

The timeout estimate uses no search. Its log loss fell from 0.51987
to 0.39191. The change was −0.12796 with a 95% interval of
[−0.13695, −0.11897]. The Brier change was −0.03666
[−0.03939, −0.03393]. It improved in all eight windows and both
with and without increment. Weighting the 5,705 games equally
instead of weighting turns equally gave a Brier change of −0.05822.

The largest absolute calibration gap across ten equal-count risk
groups dropped from 21.15 to 1.76 percentage points overall.
Some subsets still missed by more. The largest gap was 7.35 points
at zero seconds and 5.47 points on games with increment. Among
899 turns from games with zero starting time, the Brier change
was −0.00186 [−0.00499, +0.00126].

## Effect on the game forecast

We left the frozen v6.1 played-move score and conditional draw
probability alone. A flag gives the mover zero points, or half a
point if the opponent cannot win on material. Live expected points
mix these outcomes with the score conditional on playing a move.
The table uses only the affected turns. Score log loss counts
draws as half a point. The three-outcome loss scores the probability
of the actual win, draw or loss. Intervals use paired changes and
cluster by game. They do not account for repeated players.

We first checked depth 12 on the first 250 eligible games in each
window, matching the same 1,666 turns as depth 6. The change in
score loss was −0.00557 [−0.01237, +0.00122]. Given that uncertainty
we extended depth 12 to all 24,000 games without changing the model.
The larger depth-12 comparison is a follow-up on the same sample.
Stockfish starts fresh for each position. The score model uses
the current evaluation and two previous evaluations where available.

| Classical Stockfish 16 | v6.1 | New | Change with approximate 95% interval |
| --- | ---: | ---: | ---: |
| Depth 6 score log loss | 0.31992 | 0.31514 | −0.00479 [−0.00751, −0.00206] |
| Depth 6 three-outcome loss | 0.38472 | 0.37849 | −0.00623 [−0.00946, −0.00300] |
| Depth 12 score log loss | 0.32094 | 0.31642 | −0.00452 [−0.00729, −0.00175] |
| Depth 12 three-outcome loss | 0.38143 | 0.37557 | −0.00587 [−0.00922, −0.00252] |

At both depths the score loss improved in six of eight windows.
The largest live score calibration gap on these short-clock turns
rose from 1.82 to 2.21 points at depth 6 and from 2.69 to 3.09 at
depth 12. Check that last figure on fresh games before broadening
the trial. Averaging over all decisions, including unchanged
predictions, gives a score loss change of only −0.000064 at depth 6
and −0.000061 at depth 12.

## Reproduction

Start with the local windows, rosters and classical Stockfish 16
from [the v6.1 setup](v61-reproduction.md). Run from the repository
root. The fit rewrites the experimental clock export. Caches and
intermediate game rows stay under `data/v62/clock`.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export LOKY_MAX_CPU_COUNT=1
python research/scripts/clock_v62.py prepare
python research/scripts/clock_v62.py fit
python research/scripts/clock_v62.py goldens
python research/scripts/clock_v62.py test
python -m pytest research/tests/test_clock_v62.py
cd app
npm test -- --maxWorkers=1 src/model/clockV62.test.ts
VITE_SWINDLEFISH_CURVE=v6.1 VITE_SWINDLEFISH_CLOCK=last3 npm run build
```

[The aggregate results](v62-clock.json) include the export hashes,
all selection scores and sensitivity checks. The browser loads
the 170,122-byte export only for the enabled v6.1 trial and uses
the existing clock estimate if loading fails. Synthetic 15+0 and
0+1 games check Python and TypeScript parity through a final
unplayed turn in check.
