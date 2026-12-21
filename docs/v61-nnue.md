# Stockfish 16 in the browser

20 December 2026 · [Measurements](v61-nnue.json) · [V6 data](v6-experiments.md)

I recommend offering NNUE as an option for deeper review. V6 made better
predictions with NNUE on October games. A typical 20-line search took
about three extra seconds at depth 12 on this Mac. A player who reviews
a whole game pays that cost on many positions.

The browser matched native Stockfish in all 912 searches. I verified
3,363 ranked moves and scores, including mate distance. That result
supports using larger native samples to measure model changes with
this single-threaded configuration.

## Accuracy and latency

Lower log loss means a better forecast. All three settings use the
same v6 weights. Times are medians in Chromium 158 with a local server.

| Search | Decisions | Classical depth 12 | NNUE depth 12 | NNUE depth 11 |
| --- | ---: | ---: | ---: | ---: |
| One line, log loss | 256 | 0.58531 | 0.56368 | 0.56273 |
| One line, seconds | 256 | 0.332 | 0.510 | 0.415 |
| Up to 20 lines, log loss | 48 | 0.53959 | 0.52344 | 0.53020 |
| Up to 20 lines, seconds | 48 | 3.729 | 6.835 | 4.498 |

At depth 12, the change from classical to NNUE was −0.02163 on
the single-line browser sample. Its paired 95% interval was
[−0.03436, −0.00890]. The corresponding interval for 20 lines
was [−0.04230, +0.00999]. The 48-position sample leaves considerable
uncertainty. The engines picked the same first move in 163 of 256
single-line searches and 30 of 48 wider searches.

For a broader estimate, the 6,383 played positions across all 800
October games in the native depth-12 sample gave a smaller gain.
Loss fell from 0.58336 to 0.57562, a change of −0.00774
[−0.01333, −0.00215]. The expected score shifted by more than five
points out of 100 on 1,632 positions. The browser samples are subsets
of these games, so the results do not count as independent replications.
V6 trained on NNUE scores. This comparison cannot decide whether NNUE
would beat a forecast model specifically trained on classical inputs.

Reducing NNUE depth to 11 saved 34% of median 20-line search time.
The observed change in 20-line loss versus NNUE depth 12 was
+0.00676 [−0.00142, +0.01494]. Keep depth 12 for the move classifications
until a larger study measures the risk of changing the candidate list.

In a separate check I served the weights under a different URL and
confirmed the worker loaded them. When that URL returned HTTP 404, the
worker still sent `readyok` after the download failure. Its next search
reported missing weights and returned no move. An app should verify
network loading and evaluator activation before it trusts a search.

## What the test exercised

I loaded the app's installed Stockfish.js 16.0.0 single-threaded script
and WebAssembly binary in a Chromium worker. The browser ran on the
Mac mini. Each evaluator had its own worker and a 16 MB hash table.
Only one worker searched at a time. I checked that the deployed NNUE
weights and the native weights shared a SHA-256 digest. The weights
occupy 40,119,326 bytes before any transport compression.

The browser sent the absolute network URL through the UCI EvalFile
option and then enabled Use NNUE. Initialization required
`Load eval file success: 1`. Each completed search also had to identify
its evaluator in the engine's output. These checks matter because the
JavaScript file has "nnue" in its name even when classical evaluation
is active.

The game URL hash selected 256 distinct October games. A separate hash
chose one sampled, non-forced decision per game. I excluded unplayed
timeout turns. The first 48 games also got a 20-line search, or every
legal move if fewer than 20 were available. The engine started from
the pre-move FEN and received `ucinewgame` before every search.
Every search used one thread. An initial warmup ran before timing.
The test rotated the order of the three settings across decisions.

Timing starts before the search commands and ends when the browser
receives `bestmove`. It includes worker messaging and hash resets. It
excludes startup, network transfer and writing benchmark records.
Shared CPU load and the browser's background tab scheduling can affect
these times. They do not predict end-to-end review time on a phone.
The experiment only tested the single-threaded build.

The forecast comparison uses the frozen v6 score model and the actual
game result. All earlier evaluations come from depth-12 single-line
searches in the same mode. The depth-11 trial changes only the current
evaluation, so it tests an approximation to a cheaper configuration.
It does not estimate a complete game history searched at depth 11.
Shortlist searches use the best score from the candidate list. The
full native comparison uses single-line evaluations throughout.
Intervals use paired differences clustered by game.

## Reproduce

Install app dependencies and follow the [v6 data setup](v6-reproduction.md)
through the depth-12 rows for both engines. Start the test from the repository root.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 POLARS_MAX_THREADS=1
python research/scripts/browser_nnue_v61.py
```

Open the test URL once on the same machine. It runs without interaction,
serves only the test assets and anonymous positions on loopback and
shuts down after collecting all searches. Close the tab and verify each
candidate against native Stockfish.

```sh
python research/scripts/score_nnue_v61.py
python -m pytest research/tests/test_nnue_v61.py
```

Both commands for collecting and scoring searches accept `--classical`
and `--nnue` parquet directories. The classical directory may contain
extra games. Each paired game must have the same positions and results
in both directories. Use identical `--count`, `--multi` and `--out`
arguments for collection and scoring. Use a fresh output directory for
each run. The default, `data/v61/nnue`, keeps raw search records local.
