# Reproducing the v6.1 experiments

Start in the repository root. The [plan](v61-protocol.md) specifies
the splits and selection rule. Use the [v6 setup](v6-reproduction.md)
through the classical risk fit, plus the v5 data and engines it lists.
The browser benchmark has its own [instructions](v61-nnue.md).
Use the original Stockfish 16 binary, weights and npm package. Engine
caches depend on these versions. The app and offline unit tests can
use the exported weights without downloading any games.

A refit replaces the experimental weights and fixtures. Use a separate
copy if preserving the originals. Keep the archive windows, game IDs,
player hashes and move lists under the ignored data directory. Only
aggregate reports, model files and anonymized fixtures belong in the
repository. The local caches can be large.

## Samples and search

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export LOKY_MAX_CPU_COUNT=1
python research/scripts/sample_v61.py
python research/scripts/rows_v61.py base expand calibrate october --workers 6
python research/scripts/rows_v61.py broad classical nnue --workers 6
python research/scripts/failure_v61.py
```

Each window comes from the public Lichess standard rated archive.
We reuse v6's eight windows per month at phase 0.6727 for the matched
experiment. Another eight at phase 0.19837 supply the additional training
games and November evaluation. The selection hash ignores whether a
game has an analysis tag. The script that reads additional archives
accepts only January through August and November 2026.

Stockfish uses one thread and clears the search state between positions.
Depth 6 uses a 1 MB hash table, depth 12 uses 16 MB. The training
features need at most two preceding evaluations. The test data include
ten for the older models. For a game with n plies, sample after plies
1 through n−1 by taking a four-ply circular block with a hashed start.
The denser experiment includes a second block half a game away.
Use every eligible position in games shorter than the sample.
A final turn that ends on time enters only the live forecast.

## Fitting and choosing a curve

```sh
export OMP_NUM_THREADS=4
python research/scripts/fit_v61.py short
python research/scripts/fit_v61.py same
python research/scripts/fit_v61.py wide
python research/scripts/fit_v61.py select
export OMP_NUM_THREADS=1
```

The short fit uses the same 256,000 games as v6 and up to four
positions per game. It shares the opening, flag and draw models with
the eight-position fit on those games. The wide fit uses 512,000 games
and up to four positions each. Those two full fits rebuild all four
forecasts. Tree settings match v6. All risk and board forecasts use the
side to move as their reference.

Each score fit has three calibration options. The first uses v6's
positive slopes by game phase and rating gap. The second adjusts the
centre and both tails of the log odds, with changes depending on the
clocks and engine evaluation. Positive slopes preserve the direction
of each change with history held fixed. The third fits those adjustments
again at depth 12, shrinking the weights toward the depth-6 fit.

The depth-6 calibration uses 28,800 September games. The first 100
games per window supply 800 distinct depth-12 observations at the game
level. Games 601 to 900 in each window supply the 2,400 positions used
to fit the combination models. The flag calibrator uses all 29,600
games outside that combination sample. The nine candidates compete on
the average of October's two losses. Recalibrating frozen v6 on the
same classical sample is a separate control.

## Human decisions and freeze

Run the [move policy steps](v61-policy.md#reproducing-the-comparison)
through export. They select the policy on September games. Then run
the paired searches. The browser variant here runs the single-threaded
npm WebAssembly module under Node. The separate browser benchmark runs
the worker in Chromium.

```sh
python research/scripts/pairs_v61.py train check test browser --workers 3
python research/scripts/combine_v61.py train check test browser fit
cp data/v6/native-risk.json app/src/model/modelMistakeNNUE.json
python research/scripts/validate_v61.py --freeze
python research/scripts/validate_v61.py
python research/scripts/combine_v61.py evaluate
python research/scripts/fit_policy_v61.py evaluate --mode classical \
  --input data/v61/pairs/holdout.jsonl --output data/v61/policy/holdout.json
python research/scripts/report_v61.py
```

The freeze checks the existing v6 fingerprints and the selected score,
policy and combination weights. It refuses to overwrite a different
record. A new fit can vary across library versions. Preserve the
original record and write a new one in a separate study in that case.
The policy evaluator also refuses to overwrite its output.

The primary score comparison uses native single-line searches.
The combination test uses the same score and adds current and reply
candidate lists. For each game, the lowest hash among sampled non-forced
turns chooses the decision. The program generates the position after
the engine's best move, credits the increment and assumes zero time
spent. It skips replies when the game is over or the reply is forced.
Every comparison gets the same assumed continuation. The search
control sees the two engine scores, safe-move fractions, second-choice
drops, candidate counts and whether a reply exists. Additional terms
give the forecast mistake probability and expected loss of the player
to move, then those of the opponent. The actual move is used only for
evaluation. The independent mistake judge runs NNUE at depth 10.

Two secondary comparisons replay the annotations in November's tagged
games and replace the current evaluation with the WebAssembly score.
The former uses all available earlier annotations. The latter keeps the
earlier single-line searches fixed. The policy files store a scalar for
a forced mate. For these cases the code recovers the mate distance
with native Stockfish and requires an exact match for every candidate
and score. The secondary comparisons do not enter selection.

## Verification

```sh
python research/scripts/generate_v6_goldens.py --v61
python research/scripts/generate_v6_goldens.py --nnue
python -m pytest research/tests -o addopts="" -q
ruff check research
cd app
npm test -- --maxWorkers=2
npm run build
VITE_SWINDLEFISH_CURVE=v6.1 npm run build
VITE_SWINDLEFISH_EVAL=nnue VITE_SWINDLEFISH_CURVE=v6 npm run build
```

The expected-score report lives in `data/v61/scores.json`, the two-sided
tests in `data/v61/combined.json` and the human move tests in
`data/v61/policy/holdout.json`. The November samples overlap across
search settings by design. Count them once when estimating the total
number of games. The Chess.com sample reuses the v6 comparison.
