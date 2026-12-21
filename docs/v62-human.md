# Compact human moves in the browser

The [TypeScript predictor](../app/src/model/human.ts) reproduces the
[September selection](v61-policy.md) without a server, a new engine
search or Maia weights. The two networks use the same float32 weights
as Python. A separate classifier estimates the chance that the player
will give up more than five percentage points on the engine's score
scale. The classifier and its calibration depend on whether Stockfish
uses classical evaluation or NNUE.

## What matched

I replayed the complete [November move sample](v61-experiments.md#predicting-a-persons-move)
through the compiled JavaScript. It contains 640 games and 12,094
candidate moves from classical WebAssembly searches at depth 12.
I used the existing searches and the frozen policy. This checks the
implementation on the same data as the earlier study.

- All 1,064,272 float32 feature values matched Python byte for byte.
  Every candidate had the same algebraic notation and rank.
- The largest difference in move probability was below 0.000000285.
  The largest difference in mistake risk was below 0.000000000001.
  JavaScript and NumPy round intermediate sums differently.
- The model picked the played move first in 270 games, or 42.2%.
  It ranked it in the top three in 439 games, or 68.6%. Both measures
  include the 32 games where the player chose a move outside the search.
  Conditional move log loss was 1.76975 across the other 608 games.
  Mistake log loss was 0.48683 across all 640.

The [unit tests](../app/src/model/human.test.ts) cover both risk trees
on 15 constructed positions with 183 candidates. They include castling
in both directions, en passant by either colour, underpromotion, pinned
pieces, a two-move check evasion and mate. The NNUE tests check numerical
agreement on those cases. The November accuracy figures above apply
only to classical searches.

## Cost

The two networks and frequency table take 36,264 bytes compressed with
gzip. The classical risk asset adds 17,568 bytes, for 53,832 bytes in
total. The NNUE version uses 17,447 bytes for its risk asset. The build
can emit both risk assets. The predictor loads only the selected one.

The [timing run](v62-human.json) used Vite 8.2.1 production modules
under Node 22 on a shared Apple Silicon Mac. Loading the standalone
classical module and assets from disk took 8.8 ms. Its entry module,
including chess.js and shared code, was 16,035 bytes compressed.
After the 15 test positions, I measured the first call on each November
decision and repeated it to check the cache. Median time was 3.28 ms
per uncached decision and 0.0084 ms for a cache hit. The 95th percentiles
were 6.19 ms and 0.022 ms. These timings exclude Stockfish, downloads
and page rendering. Browser and phone timings may differ.

## Use and limitations

Set `VITE_SWINDLEFISH_POLICY=human` with a review curve that supports
mistake risk, such as `VITE_SWINDLEFISH_CURVE=v6.1`. The review
[loader](../app/src/model/movePrediction.ts) handles initialization.
For direct use, await `loadHumanModel()` once, then call
`humanPrediction(input, candidates)` synchronously. The result contains
`risk` and a sorted `moves` array with `uci`, `san` and `probability`.
The probabilities sum to one across the searched moves. They cannot
estimate the probability of an omitted move.

Supply the board before the move. The seven history inputs are both
ratings, both clocks, time control base, increment and elapsed half-moves.
Use seconds for time. Candidates need consecutive
ranks beginning at one, legal UCI moves and centipawn scores from the
mover's perspective. Mate uses ±10000. The model returns `undefined`
until loaded and on incomplete inputs, forced decisions or partial
searches. It needs 20 candidates or every legal move when fewer exist.
No later clock, played move, continuation or game outcome enters the
prediction. Only the evaluation script looks at the outcome labels.

Other policies can call `humanFeatures(fen, history, candidates)`
without the frequency table to skip the network inputs. Pass its
`context` and `losses` to `riskFromWeights` with the policy's own
weights, tree and calibration. Weights must be nonnegative, in engine
order, with positive total mass. The helper normalizes them within
the search before computing risk.

## Reproduce

The app tests use the checked-in weights and synthetic examples.
After installing app dependencies, run from the repository root.

```sh
cd app
npm test -- src/model/human.test.ts --maxWorkers=1
./node_modules/.bin/tsc --noEmit
```

Regeneration and the full comparison need the local [v6.1 study
caches](v61-reproduction.md#human-decisions-and-freeze). Start in the
repository root. The exporter verifies all three source files against
the [recorded hashes](v61-policy-results.json) and replaces the four
app JSON files. The comparison keeps individual decisions under the
ignored data directory.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export RAYON_NUM_THREADS=1
python research/scripts/human_v62.py export
python research/scripts/human_v62.py sample
node research/scripts/human_v62.mjs
```

The [runner](../research/scripts/human_v62.mjs) compares every position
with the [Python output](../research/scripts/human_v62.py) and checks
aggregate scores against the original holdout report. It writes
`data/v62/human/report.json` only after the checks pass.
