# Reproducing the depth-11 comparison

The [study plan](depth11-protocol.md) fixes the primary comparison
and the sample. The standard app build and the offline unit tests
work without game data or Maia networks.

## Inputs

Start with the [November archives and frozen fits](v61-reproduction.md)
and the [previous replay setup](v62-reproduction.md). The search script
checks the old November rosters, including the 24,000 clock-study
games. The reference check needs `data/v62/isolated/search.jsonl`
from the earlier timing experiment.

Use the original Stockfish 16 binary and the 40,119,326-byte NNUE
network distributed with the app's Stockfish package. The search script
checks the file digest, engine version and evaluator messages. The
browser comparison needs the [private Maia files](v62-maia.md#local-setup).
Keep the private builds and raw study data local. All commands start
at the repository root unless they change directories explicitly.

## Compute the searches

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
python research/scripts/search_depth11.py --verify
python research/scripts/search_depth11.py --workers 7
```

The first command with Python checks all 144 searches from the
[isolated benchmark](v62-latency.json). The second computes three
independent searches for every board in each new game. Select the
games with indices 516 through 547, counting from zero after
eligibility checks in each November window. A hash chooses the
reviewed side. Every game contributes, including short games, games
with analysis, draws and games that end on time.

Each worker runs one game at a time. It rotates the order of the
three settings by game and clears the hash table between positions.
A separate 2 MB, depth-10 NNUE process judges the actual human
move. The app never receives those judgments. Elapsed time includes
contention from other jobs. The numbers cannot predict the time to
review a game on someone's phone.

Individual games go into `data/depth11/games`. Rerun with the same
inputs to resume. The manifest includes the game roster digest, engine
and network digests, and the protocol digest. An interrupted game
needs a new search. Only complete game files count.

## Replay the recorded moves in Chromium

```sh
cd app
node bench/build.mjs classical maia depth11
node bench/build.mjs nnue maia depth11
node bench/build.mjs nnue11 maia depth11
cd ..
python research/scripts/replay_depth11.py classical
python research/scripts/replay_depth11.py nnue
python research/scripts/replay_depth11.py fast
```

Run the three Python commands in separate terminals to overlap the
replays. Each listens on a temporary loopback port and prints the
port number. Open `http://127.0.0.1:PORT/bench/replay.html` in a
clean Chromium tab on the same machine. Close each tab when its
server exits. The tabs wait for any outstanding native searches.

Each browser uses the actual app parser, review code, full Maia
worker, clock model and evaluator-specific risk estimates. The
Stockfish inputs come from the corresponding native run. In each
of the first eight games, the browser also searches the middle
decision for each side with a live single-threaded Stockfish worker.
It checks every rank, move, score and mate distance. A mismatch
stops the run. Recorded candidates include only the first move of
each line, so this test cannot judge variation playback.

The first attempt exposed a PGN parsing failure. A second pass
exposed the 180-second fallback on the initial clock of 0+1 games.
The reported runs start from game one with both fixes. All three
use the same native searches. Packaging checks later moved the
build-time evaluator check next to the Stockfish network import.
That edit removed an unused asset from classical builds. It kept the
evaluator selection and search depths identical.

Build inside a fresh study directory or move old browser bundles and
their matching replay outputs aside together. Static assets can
accumulate when Vite builds outside the app directory. Each replay
refuses to mix different manifests.

## Summarize

```sh
python research/scripts/score_depth11.py
python research/scripts/compact_reports.py
```

The [report](depth11-results.json) contains aggregates only.
`classical` means classical depth 12, `nnue` means neural depth 12 and
`fast` means neural depth 11. The scorer verifies the game and build
manifests, candidate lists, clock readings, sides, moves and outcome
alignment. It requires a probability for every eligible move and
checks that all predictions sum to one within their respective
searches.

A game result contributes 1, 0.5 or 0 for the player to move. The
primary analysis averages log loss over that game's scored turns
and then averages over games. The per-turn comparison instead
weights each turn equally. For both, the 95% intervals use
1.96 times the standard error of paired differences clustered by
game. The worst decile gap uses ten equally sized groups of turns
sorted by forecast. The JSON expresses gaps as fractions.
Mistake labels use the independent judge's score drop of more than
five percentage points. Move log loss uses only human decisions
covered by all three searches. Missing moves still count as misses
in the hit rates.

The later `classical_followup` section uses the saved classical
depth-12 forecasts for all four curves. The field `played` holds
the v6.1 expected score before the move. The calibration bins use
the project's quantile boundaries and keep ties together. The
disagreement checks use the same side-to-move evaluation for each
reference and resample whole games 1,000 times. This follow-up
used the same November replays and left the primary analysis intact.

## Follow up on disputed grades

After seeing the primary results I selected the reviewed moves on
which the two NNUE depths placed the practical score loss on opposite
sides of 0.10. The app counts a loss strictly above 0.10 as a mistake
or worse. This is separate from the five-point engine label used to
measure the pre-move risk forecast.

```sh
python research/scripts/threshold_depth11.py
cd app
node bench/audit-endings.mjs
node bench/threshold.mjs
cd ..
```

For each disagreement, rerun the position with up to 20 moves and
its successor with one at depth 14. The [endings audit](depth11-endings.json)
checks the pre-move scores and recomputes the labels on all 256
games with the current grader. A fresh replay verifies the corrected totals.
Only the original browser cache can reproduce the counts of changed labels
and costs. The audit writes its own comparison to `data/depth11/endings-check.json`
and preserves the historical report. The threshold script skips a dispute
only when a terminal board now settles it. For each remaining case it
checks both original costs before replacing the two searches.
It repeats the calculation using each original evaluation history.
It counts agreement on the ten-point threshold only when both
histories give the same answer. The [follow-up](depth11-threshold.json)
uses the same Stockfish version and neural network, so agreement
does not provide an independent measure of correctness.

## Verify the software

```sh
python -m pytest research/tests/test_depth11.py research/tests/test_replay_v62.py -ra
ruff check research
node --test app/scripts/search-assets.test.mjs research/tests/*v62.test.mjs
git diff --check
cd app
npm test -- --maxWorkers=2
./node_modules/.bin/tsc --noEmit --target es2022 --module ESNext --moduleResolution bundler --strict --skipLibCheck --resolveJsonModule bench/replay.ts src/vite-env.d.ts
npm run build
npm run build:trial
VITE_SWINDLEFISH_EVAL=nnue npm run build:trial
VITE_SWINDLEFISH_EVAL=nnue11 npm run build:trial
```

Check for zero ONNX networks in `app/dist/` and nine in each private
build. Only the two NNUE builds should contain a `.nnue` file. See the
[app instructions](../app/README.md#predicting-moves-and-timeouts)
for the private trial commands.
