# Predicting human moves with v6.1

I recommend the new compact predictor for experiments that need a
distribution over human moves. It put the actual move in its top three
22 more times than v6 across 800 October games. I would wait for a larger
browser test before changing the app's mistake estimates.

## What the predictor sees

The [offline predictor](../research/swindlefish/winprob/policy_v61.py)
estimates a distribution over the moves returned by a Stockfish search.
Every candidate gets a score from the same small neural network. A softmax
across the candidates turns these scores into probabilities. In v6,
separate binary classifications estimated each move's probability before
normalization.

I used the January through August games in the [v6 sample](v6-experiments.md).
I excluded all 15,360 games with teacher labels before counting familiar
moves. That left 1,917,922 decisions from 240,640 games. The table counts
how often players move between two squares, with the board flipped
vertically for Black. Promotions with the same origin and destination
share a count.

From that same pool I sampled one decision in each of 128,000 games,
2,000 per archive window. The first network learned to distinguish the
played move from up to five uniformly sampled legal alternatives.
It gets ratings, clocks, game phase and board geometry. It has no engine
scores or ranks. The second network adds the first network's score to
88 inputs. These include piece development, threats after the move,
possible recaptures, the number of ways to escape check and other
candidates that move the same piece. The recapture estimate considers
up to six cheapest replies and can overlook pins. Both networks use one
hidden layer of 48 tanh units.

The second training set used the same 15,360 games as v6, with
one non-forced decision per game. Stockfish used classical evaluation
at depth 7, with up to 20 lines. The selected training target gave 75%
weight to Maia's move distribution within the candidate set and 25% to
the played move. Moves outside the search contribute no human target
weight. I picked the model with the lowest conditional log loss across
480 September positions at depth 12 using classical evaluation. I used
September again to calibrate mistake risk. The selection figures below
are optimistic estimates of future performance.

| Policy training | Conditional log loss | First choice correct |
| --- | ---: | ---: |
| v6 compact trees | 1.9690 | 36.0% |
| v6 trees trained on played moves alone | 1.9562 | 36.7% |
| Grouped softmax on v6 inputs | 1.9630 | 37.5% |
| Extended inputs, humans only | 1.9101 | 39.2% |
| Extended inputs, Maia only | 1.8774 | 38.1% |
| Extended inputs, mixed target | 1.8817 | 39.6% |
| Extra human games, human target | 1.8519 | 42.9% |
| Extra human games, Maia target | 1.8566 | 42.3% |
| Extra human games, mixed target | 1.8300 | 42.1% |
| Full Maia on the same candidates | 1.5681 | 46.3% |

Log loss measures probability assigned to the played move when that
move was in the search. First choice and top-three accuracy count
every decision, including moves the search missed. Full Maia uses its
actual probabilities restricted to each search. Its rating bands run
from 1100 to 1900 in steps of 100. At prediction time the model
has no access to the played move, the game result or the mistake label.

## October results

Across 800 games the browser engine included the played move in 763
candidate lists. The first engine choice matched the player 38.9% of
the time. I kept exactly those lists for every model, including full
Maia, and used the model picked in September for all v6.1 comparisons.

| Policy | First choice | Within top three | Conditional log loss |
| --- | ---: | ---: | ---: |
| v6 compact | 43.63% | 67.13% | 1.8143 |
| v6 trained on played moves alone | 42.88% | 66.63% | 1.8119 |
| Grouped softmax on v6 inputs | 41.75% | 67.38% | 1.8179 |
| Extended inputs, mixed target | 43.25% | 71.13% | 1.7414 |
| Extra games, human target | 42.13% | 68.63% | 1.7147 |
| Extra games, Maia target | 44.75% | 69.38% | 1.7230 |
| v6.1, extra games and mixed target | 45.13% | 69.88% | 1.7135 |
| Full Maia | 47.00% | 77.38% | 1.5281 |

The new training objective alone barely changed log loss. The larger
gain came with the extended inputs, including the move frequency table.
The extra network cut another 0.0279 from log loss, with a paired 95%
interval of 0.0044 to 0.0514 for that reduction. With that network,
training on played moves alone came within 0.0012 of the mixed target.
The interval for that difference spans zero. A model without the extra network had
the best top-three accuracy among the small models. I kept the original
selection to avoid picking a winner on October.

Against v6 compact, the change in log loss was −0.1008 with an approximate
95% interval of −0.1414 to −0.0601. The gain in top-three accuracy was
2.75 percentage points, interval 0.26 to 5.24. The first-choice gain
of 1.50 points was less certain, interval −1.14 to 4.14. In 122 games
where the mover was rated at least 2000, first-choice accuracy fell
from 45.9% to 41.8%. That pattern reversed in the larger depth-7 sample
below, where it rose from 45.0% to 46.8% in 393 games.

### Does it predict mistakes better?

A mistake means a loss of more than five percentage points on the
[Stockfish score conversion](../research/swindlefish/winprob/mistake.py).
Separate depth-10 searches before and after the move supply the label.
I retrained the v6 risk classifier with the new move probabilities.
The classifier sees the estimated probability of choosing a safe move,
among other summaries. Two folds keep each training game's move out of
the model that supplies its probabilities. I calibrated each classifier
on September games at the matching depth.

| Search | Games | v6 compact loss | v6.1 loss | 95% interval for change | Full Maia loss |
| --- | ---: | ---: | ---: | ---: | ---: |
| Browser, classical depth 12 | 800 | 0.4776 | 0.4723 | −0.0158 to +0.0051 | 0.4510 |
| Native NNUE depth 12, same games | 800 | 0.4695 | 0.4618 | −0.0180 to +0.0026 | 0.4448 |
| Native NNUE depth 7, extra games | 2,400 | 0.4700 | 0.4622 | −0.0131 to −0.0026 | 0.4531 |

On the browser searches, counting safe moves scored 0.4911 and the v6
classifier with human-only training scored 0.4777. Judging the same games
at depth 12 gave 0.4575 for v6 compact and 0.4536 for v6.1. Neither
label depth settles whether browser mistake estimates improved.

In a follow-up I excluded the first 800 games and used the 2,400
other October games with native depth-7 searches. I kept the same model
weights and recalibrated mistake probabilities on 2,560 September
games. Move log loss fell from 1.8545 to 1.7329 on the 2,291 covered
positions. Top-three accuracy rose from 67.21% to 70.13%. This supports
the gain in move prediction. The improvement in mistake loss at depth 7
needs checking on fresh browser searches.

Each game contributes one paired observation. The intervals treat
games as independent and omit uncertainty from model fitting, repeated
players and testing several variants. October is a development sample.

## Using the predictor offline

The [weights](../research/swindlefish/winprob/policy_v61.json) contain
the two small networks and counts for the 4,096 ordered pairs of squares.
Their SHA-256 digest is
`8df3a2e0612ff70050a1e7d952f9780f63699f96276d0e2dcefc9aa53f0d7abf`.
They occupy 172,187 bytes, about 78 kB compressed. Inference requires
the project's Python environment and an existing candidate list.
It runs without network access, the Lichess archives or Maia.

```python
from swindlefish.winprob.policy_v61 import load_policy, move_weights

model = load_policy()
weights = move_weights(model, row)
choice = row["moves"][weights.argmax()][0]
```

Supply `row` as a dictionary with the pre-move `fen`, elapsed half-moves
in `ply`, `stm_rating`, `opp_rating`, `stm_clock`, `opp_clock`,
`base_seconds`, `increment` and `moves`. Clocks and increments are in
seconds. Use two or more legal moves and the complete top 20, or all
legal moves when fewer exist. Each entry is a UCI move and centipawn
evaluation from the mover's perspective, in engine rank order.
Mate scores use +10000 or −10000. Returned weights have the same order
and sum to one within the search. No tail probability is estimated.

The Python module provides move probabilities. Both risk models and the
v6 references live in the local research cache. The [browser follow-up](v62-human.md)
checks the feature extraction, including the recapture logic, and
adds an opt-in predictor to the app.

## Reproducing the comparison

Use the local [v6 caches](v6-reproduction.md) from the repository root,
including the October WebAssembly searches, the v6 risk models, and
the Maia weights and Lc0 executable. The first steps write under
`data/v61/policy`. The final export updates the research weights and
[aggregate results](v61-policy-results.json) in the checkout.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export LOKY_MAX_CPU_COUNT=1 MKL_NUM_THREADS=1
python research/scripts/fit_policy_v61.py prepare
python research/scripts/fit_policy_v61.py fit
python research/scripts/fit_policy_v61.py test
python research/scripts/fit_policy_v61.py replicate
python research/scripts/fit_policy_v61.py export
python -m pytest research/tests/test_policy_v61.py
```

For new evaluation files, run `fit_policy_v61.py evaluate` with
`--input` and `--output` paths, plus `--mode classical` or `--mode nnue`.
Use the one-position-per-game JSONL schema from
[the label generator](../research/scripts/mistake_rows.py), with
`site`, `played` and `target` as well as the inference fields.
The scorer can regenerate missing Maia probabilities. It checks that
game IDs do not overlap its training, validation or October test sample.
