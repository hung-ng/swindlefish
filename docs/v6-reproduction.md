# Reproducing v6

Use the repository root. The trained weights and golden fixtures are
part of the app. Testing the app does not require raw games, native
engines or Maia. Fitting takes the [v5 prerequisites](v5-reproduction.md),
including the Stockfish 16 executable, Maia networks, Lc0, v3.4 and v2
reports, the pregame-rating Chess.com calibration tables and the v5
depth-12 November and Chess.com transfer samples. The temporal network
and ONNX checkpoints are unnecessary. Install the app dependencies for
the Stockfish WebAssembly comparison.

The scripts cache local data under `data/v6`. Keep the raw PGNs, game
URLs and hashed player IDs private. Start with a fresh cache when changing
engine builds or sample definitions. Run a new fit in a separate copy of
the repository if preserving the frozen exports. The fit, calibration and
fixture scripts write files under `app/src/model`. The freeze and report
steps update the corresponding files under `docs`.

## Refit and compare

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=4 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export LOKY_MAX_CPU_COUNT=1
python research/scripts/sample_v6.py
python research/scripts/audit_v6.py
python research/scripts/rows_v6.py train
python research/scripts/rows_v6.py test
python research/scripts/rows_v6.py deep
python research/scripts/rows_v6.py classical
python research/scripts/fit_v6.py
python research/scripts/validate_v6.py
python research/scripts/scale_v6.py fit
python research/scripts/scale_v6.py test
```

The sampling phase is 0.6727. The hash order is deterministic inside
each of eight windows per month. Each training or calibration window
supplies 4,000 games, and each test window supplies 500. The first 100
in each October window also get both depth-12 searches. Games that
already have analysis tags receive the same treatment as every other game.

## Reproduce both mistake fits

```sh
export OMP_NUM_THREADS=1
python research/scripts/mistake_rows.py train cal test cal12 test12 chess chess12 chess_mixed chess_mixed12
python research/scripts/fit_mistake.py fit
python research/scripts/fit_mistake.py calibrate
python research/scripts/fit_mistake.py test
python research/scripts/wasm_v6.py search
python research/scripts/wasm_v6.py windows
python research/scripts/wasm_v6.py test
python research/scripts/check_classical_v6.py
python research/scripts/classical_v6.py
export OMP_NUM_THREADS=3
python research/scripts/fit_classical_v6.py fit
python research/scripts/fit_classical_v6.py calibrate
python research/scripts/fit_classical_v6.py test
python research/scripts/fit_classical_v6.py freeze
python research/scripts/generate_v6_goldens.py
python research/scripts/report_v6.py
```

The first fit keeps the native NNUE candidate weights under `data/v6`.
The final fit exports the compact policy and mistake trees trained on
classical candidate searches. Both use the original NNUE mistake labels.
The evaluation of the final October predictor uses the actual npm
single-threaded WebAssembly output, one position per game. No teacher
model is loaded in the browser.

## Monthly check

The v5 monthly driver owns the sample. The v6 driver verifies the frozen
exports and reads that same sample. It refuses to overwrite a December
report. Run only the rehearsal until the December archive is available.

```sh
python research/scripts/december_v6.py rehearse
```

After publication, use the v5 monthly comparison once, then run v6.
If v5 has already prepared the December sample, skip the first command.

```sh
python research/scripts/december_v5.py december
python research/scripts/december_v6.py december --risk
```

The forecast comparison uses the original v5 single-line NNUE searches.
The optional risk check needs the local frozen control fits and the
app's npm package. It runs the classical WebAssembly engine and a
separate depth-10 judge on one eligible position per game. The driver
writes `data/v6/december-risk.json`. There is no scheduled job.

## Tests

```sh
python -m pytest research/tests
ruff check research
cd app
npm test -- --maxWorkers=2
npm run build
VITE_SWINDLEFISH_CURVE=v6 npm run build
```
