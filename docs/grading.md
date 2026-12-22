# Grading 2,000 more November games

Keep v6.1 with classical Stockfish 16 at depth 12 for the independent December check. Leave the public build on v2 until that check and a release review. V6.1 scored better per game than all three earlier curves. The extra calibration step we chose in October made too little difference to justify changing the model.

[Protocol](grading-protocol.md) · [Selection rule](grading-calibration.md) · [October results](grading-selection.json) · [November results](grading-november.json) · [December checks](grading-december.md) · [Frozen inputs](grading-freeze.json)

## What the scores mean

For each player about to move, we predicted their final score conditional on playing a move. A win counts as one, a draw as half and a loss as zero. This measures how well the forecasts behind the grades predict outcomes. It cannot tell us if every mistake label is fair or how often someone will flag before playing.

We used 250 previously unused rated Lichess games from each of eight November 2026 windows. The app replayed 133,212 moves. We excluded White's first move in each game and all unplayed final positions, leaving 131,212 forecasts. Stockfish searched up to 20 lines for the reviewed player and one for the opponent. The app used the same sequence of evaluations for all four curves.

Lower log loss is better. The primary comparison gives each game the same weight. The turn average gives long games more influence. For calibration we sort turns by forecast, divide them into ten equally sized groups and report the largest absolute gap between the predicted and observed averages in percentage points.

| Model | Game loss | Turn loss | Largest gap | V6.1 minus model, game loss with 95% interval |
|---|---:|---:|---:|---:|
| Published v2 | 0.60786 | 0.60576 | 8.11 | −0.03393 [−0.04110, −0.02676] |
| V4 | 0.59237 | 0.59014 | 2.07 | −0.01844 [−0.02519, −0.01170] |
| V6 | 0.57733 | 0.57572 | 1.67 | −0.00341 [−0.00575, −0.00106] |
| V6.1 | 0.57393 | 0.57345 | 1.84 | Reference |

V6.1 improved on v2 by 5.58% in game loss. Its turn loss was lower in all eight windows. V6 was closer. V6.1 improved on it in 1,107 games, but v6 had the smaller calibration gap. With equal weight per turn, the difference versus v6 was −0.00227 with a 95% interval of −0.00521 to +0.00066. That comparison remains uncertain. The intervals account for repeated turns within each game. They treat games as independent, even when players recur.

The worst v6.1 group averaged 23.91% predicted and 25.76% observed. Its 1.84 point gap meets the three-point limit. That limit applies to the ten score groups. Smaller groups defined by time or tactics can have larger errors.

## Where the model still misses

Bias is predicted score minus observed score in percentage points. Negative means the player did better than predicted. The loss changes below compare v6.1 with v2 per turn.

| Group | Turns | Bias | Loss change |
|---|---:|---:|---:|
| Rating below 1400 | 33,964 | −0.04 | −0.03061 |
| Rating 1400 to 1799 | 50,237 | +0.17 | −0.03064 |
| Rating 1800 and above | 47,011 | +0.21 | −0.03533 |
| Under 3 seconds | 1,400 | +3.14 | −0.14219 |
| 3 to under 10 seconds | 6,366 | −0.13 | −0.07229 |
| 10 to under 60 seconds | 40,150 | +0.01 | −0.03447 |
| 60 seconds and above | 83,296 | +0.16 | −0.02637 |
| Moves 1 to 10 | 37,414 | +0.18 | −0.02397 |
| Moves 11 to 30 | 63,067 | +0.06 | −0.02871 |
| Moves 31 onward | 30,731 | +0.20 | −0.04985 |
| Best move leads by under 5 points | 55,410 | +1.12 | −0.03268 |
| Lead of 5 to under 15 points | 5,994 | +1.03 | −0.04133 |
| Lead of 15 points or more | 3,583 | +1.96 | −0.03031 |
| In check | 8,997 | −1.98 | −0.03120 |
| Only one legal move | 1,250 | −3.61 | −0.02365 |

With under three seconds left, players scored 25.00% against 28.14% predicted. The 95% interval for bias was +0.53 to +5.76 points. On forced replies, players scored 30.52% against 26.91% predicted, with bias between −5.92 and −1.30 points. The in-check group overlaps forced replies. These are exploratory comparisons without a multiple-testing correction. The next useful test is to separate forced replies from other checks on earlier games and examine short clocks by increment. Keep that work separate from the frozen candidate.

We measure the cost of missing the best move by the gap between Stockfish's first two choices on the engine points scale. Only reviewed positions with at least two choices qualify. The bias intervals for all three gap groups include zero. The reviewed side averaged +1.13 points of bias and the opponent −0.87. Neither interval excludes zero. The [full results](grading-november.json) include both search widths and the splits by existing analysis. On the 11,819 turns from games with analysis tags, the loss change versus v2 was uncertain.

## Predicting moves

Maia picked the actual move first on 30,933 of 64,987 decisions, or 47.60%. Stockfish picked it first on 22,925, or 35.28%. The difference was 12.32 points with a game-clustered 95% interval of 11.87 to 12.78 points. Maia's top three included the move 49,300 times, or 75.86%.

Those decisions came from 1,998 games. We excluded the starting position and forced replies. We counted a miss whenever the move fell outside Stockfish's candidates, which happened 2,536 times. Maia ranked only the moves it received. Predicting a human choice says nothing about whether playing it improves the player's result.

## Why the weights stay fixed

We fitted the adjustments on 800 September games and selected on a separate 800 October games. Both samples used single-line searches. The segmented fit had the lowest eligible October game loss, improving it by 0.000021. November used the actual mix of search widths.

| Adjustment | November game loss change vs v6.1 | 95% interval | Largest gap in points |
|---|---:|---:|---:|
| Single slope | +0.000101 | [−0.000304, +0.000507] | 1.08 |
| Separate slopes | −0.000027 | [−0.000246, +0.000192] | 1.63 |
| Slopes and game context | +0.000029 | [−0.000189, +0.000246] | 1.68 |

Only the separate slopes could advance. Their interval crossed zero, so the [selection rule](grading-calibration.md) keeps the original v6.1. The single slope reduced the largest gap but raised average game loss.

## Rehearsing December

The November rehearsal passed all four [release checks](grading-december.md). The first two concern game loss versus v2 and calibration. The other two compare turn loss only where the model and each reference differ by at least ten percentage points.

| Reference | Disagreeing turns | V6.1 loss | Reference loss | Change with 95% bootstrap interval |
|---|---:|---:|---:|---:|
| Lichess formula | 49,201 | 0.53551 | 0.92091 | −0.38540 [−0.45044, −0.31918] |
| Historical Stockfish proxy | 60,590 | 0.54385 | 1.02499 | −0.48114 [−0.57374, −0.40097] |
| Stockfish 16 diagnostic | 67,736 | 0.58511 | 4.05754 | −3.47243 [−3.79363, −3.16013] |

The historical proxy holds material at 58. The separate diagnostic reconstructs [Stockfish 16's ply-dependent formula](https://github.com/official-stockfish/Stockfish/blob/sf_16/src/uci.cpp#L200-L224) from displayed centipawns. It sometimes returns exactly zero or one. The disagreement scorer clips probabilities at 10⁻¹² and 1 − 10⁻¹², so an upset against a certain prediction is expensive. The diagnostic does not affect selection. Each row covers different positions. These losses cannot be compared across rows or with the all-turn results.

The rehearsal reproduced the November scores exactly. December remains untouched. Only a separate run on the December 2026 archive can support a release review. That decision covers expected scores on played turns. The human policy and short-clock timeout model remain separate experiments.

## Reproduction

Start at the repository root with the [earlier samples](v61-reproduction.md), [clock and replay rosters](v62-reproduction.md), [Stockfish 16 engine](depth11-reproduction.md) and [local Maia setup](v62-maia.md#local-setup). The exact frozen run depends on local engine and model files. A different build may give different hashes. The checked-in aggregate results are readable without those assets.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export LOKY_MAX_CPU_COUNT=1
python research/scripts/grading_calibration.py
python research/scripts/generate_winprob_goldens.py --restore-grading
python research/scripts/grading_search.py --workers 6
python research/scripts/grading_replay.py
python research/scripts/grading_score.py
python research/scripts/grading_december.py verify
python research/scripts/grading_december.py rehearse
```

On a fresh checkout, run `--restore-grading` before replay, scoring or verification. It reconstructs the original v2 and v3.4 test fixtures from the [compact exports](artifacts.md#checking-the-v2-and-v34-predictions) and checks both SHA-256 hashes against the original manifest. It needs no training data. The app tests use the compact exports directly.

The runner uses native searches with one thread and a fresh 16 MB hash per distinct FEN and search width. Node runs the app's parser, forecast and grading code with batched ONNX inference. This experiment did not time a live browser. The [depth study](depth11.md) checked native and browser search parity on a smaller sample.

The `freeze` command created the [manifest](grading-freeze.json) after selection. Use `verify` for reproduction. The runner checks all 118 recorded files and refuses a different candidate. After the [archive list](https://database.lichess.org/standard/list.txt) includes December, run `python research/scripts/grading_december.py december --workers 6` once with the verified inputs. It saves the decision under `data/grading/december-result.json` and refuses to replace it. Keep raw games, converted weights and game-level results local.
