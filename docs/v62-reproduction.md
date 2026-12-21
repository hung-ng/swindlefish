# Reproducing the full browser reviews

The [protocol](v62-protocol.md) specifies the sample and primary
comparison. All games come from local November windows. This procedure
never needs December data. The unit tests and ordinary app build work
without any of the research caches.

## Check the inputs

Start at the repository root with the [v6.1 environment and caches](v61-reproduction.md).
The scorer checks every file in the [v6.1 freeze](v61-freeze.json),
including local calibration and training outputs. It needs the original
November rosters for v5 and v6.1, the compact policy and the v6 risk
classifiers. Keep the Stockfish 16 binary, Lc0, the original Maia
networks and the app dependencies at the versions used in those studies.

Prepare the [Maia runtime](v62-maia.md#local-setup) and the
[clock study](v62-clock.md#reproduction), including its exclusion
rosters. The [compact reference check](v62-human.md#reproduce) and
[Maia parity check](v62-maia.md#reproduce-the-benchmark) have separate
instructions. To reproduce the app exports from local fits, use
`python research/scripts/human_v62.py export` and
`python research/scripts/export_maia_risk_v62.py`. Both rewrite
checked-in inputs. The browser runs can use the supplied exports.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export LOKY_MAX_CPU_COUNT=1
cd app
node bench/build.mjs classical
node bench/build.mjs nnue
node bench/build.mjs classical human
node bench/build.mjs classical maia
cd ..
```

Build in a fresh study directory. Vite can leave old chunks in output
directories outside the app. Each run binds the browser files and the
ordered game roster to its manifest. Keep that output intact until
scoring finishes. If you need to change the build, move the old run
and its build directory aside first. The app and its benchmark page
have separate entry points.

## Run the reviews

Run each server below from the repository root. Each prints a port.
Open `http://127.0.0.1:PORT/bench/replay.html` on the same machine in
a clean Chromium tab. Keep it open until the server exits and the
tab reads Complete. The single-threaded worker runs without
cross-origin isolation. Close each tab when finished. Rerunning
the same command resumes missing games after an interruption.

```sh
python research/scripts/replay_v62.py --run classical --count 16 --size 8 --lanes 4
python research/scripts/replay_v62.py --run nnue --mode nnue --count 2 --size 2 --lanes 1
python research/scripts/replay_v62.py --run human-replay --policy human --count 16 --size 4 --lanes 1
python research/scripts/replay_v62.py --run maia-replay --policy maia --count 16 --size 4 --lanes 1
```

The first two runs search every board before a move and the final
board. A lane handles a complete game. The classical run uses four
lanes with two workers each. The NNUE run uses one lane and two
workers. They reuse each pool's in-memory cache. The last two runs
use the exact classical candidate lists and scores. They can start
once the classical manifest exists and will wait for missing games.
These replays feed the app a one-move line per candidate. They test
predictions and grading, and cannot evaluate the quality of longer
continuations shown on the board.

For the reported measurements the search runs overlapped. The
cached variants and judges also ran while the searches progressed.
Wall time and the order of intermediate completions vary with load.
The final score comparison pairs the same turns regardless of order.

The benchmark strips names and replaces each game link with a local
number. The page receives the PGN, the reviewed side and the expected
length. It uses the app's PGN parser and lazy review. The PGN contains
the actual result and continuation. The move predictors take only
the current board, pre-move context and candidate information.
The Maia worker receives a FEN, a rating and a request number.

## Label and score

```sh
python research/scripts/label_replay_v62.py classical
python research/scripts/label_replay_v62.py classical --depth 12
python research/scripts/score_replay_v62.py
python research/scripts/compact_reports.py
```

Either label command accepts `--follow` while the classical review
runs. A separate native Stockfish 16 process uses NNUE, one thread,
a 2 MB hash table and a new search for every board. The main mistake
label uses depth 10. The extra depth-12 pass checks sensitivity to
that choice and saves a complete legal Maia distribution from Lc0.
The thresholds and probability scale match the [mistake study](v6-experiments.md).
The scoring script checks legal moves, clocks, sides, expected widths,
game counts, cached candidate lists and file hashes. It stops if
an optional model changes a move cost or alters a flag estimate at
three seconds or more. It writes [aggregate results](v62-replay.json).

The full-game log loss counts a win as one, a draw as half and a
loss as zero for the player to move. Each game's positions after the
first have total weight one in the primary analysis. A second result
weights each turn equally. The 95% intervals use 1.96 times the
standard error of paired differences, summing the centered weighted
differences within games before squaring. In the JSON, `played`
identifies v6.1. The `worst_pp` field is in percentage points.
The paired `worst_decile` fields use fractions and equal-count groups,
which can split tied forecasts.

## Time the engine alone

After stopping the other jobs, run the standalone worker test with
24 positions from the earlier October benchmark. Open the loopback
URL it prints in a new Chromium tab and close the tab when it finishes.

```sh
python research/scripts/browser_nnue_v61.py --count 24 --multi 24 --out data/v62/isolated
python research/scripts/score_nnue_v61.py --count 24 --multi 24 --out data/v62/isolated
```

This alternates the three settings on identical positions after
warmup and runs one search at a time. The second command verifies
each candidate against native Stockfish before writing
`data/v62/isolated/browser-results.json`. The [latency report](v62-latency.json) keeps the browser, engine,
network, parity counts, and the position counts and milliseconds
from the single and multi sections. The October games already
contributed to development.

## Check the software

```sh
python -m pytest -ra
ruff check research
node --test research/tests/*v62.test.mjs
cd app
npm test -- --maxWorkers=2
npm run build
./node_modules/.bin/tsc --noEmit --target es2022 --module ESNext --moduleResolution bundler --strict --skipLibCheck --resolveJsonModule bench/replay.ts src/vite-env.d.ts
```

The December 20 run used the dirty checkout at `5c2808b`, including
the uncommitted v5, v6 and v6.1 files, Node 22.24.0 and Python 3.12.16.
The app passed 762 tests. The Python suite passed 608, then all seven
replay tests passed after two more cases were added. The eight Node
tests passed. Ruff, the benchmark type check and `git diff --check`
passed. Production builds passed for the default, v6.1 with each new
policy and clock enabled, and v6 with NNUE and the compact predictor.
Vite warned about large model chunks. The default and compact builds
contained no Maia runtime or networks. The private build carried the
same worker files as the benchmark.

Keep all raw inputs, browser bundles, converted weights and per-game
records under the ignored `data/` tree. A build with Maia enabled
contains all nine converted networks. Use it only for local research.
