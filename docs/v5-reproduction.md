# Reproducing the v5 study

Run from the repository root. The [results](v5-results.json) contain
aggregate scores, game counts, coefficients and intervals. No player history
or external neural weights ship with the app.

## Run the frozen monthly comparison

The local research checkout already has the dependencies, original fit reports
and engine. Use the same Python environment for each step.

```sh
export PYTHONPATH=research:research/scripts:data/v5/ort
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=2
. .venv/bin/activate
python research/scripts/december_v5.py rehearse --neural
python research/scripts/december_v5.py december --neural
```

The rehearsal uses existing November positions and network predictions.
The second command checks the public archive index and stops if the file
is absent. Once published it samples 2,000 games, scores every state from
a clean FEN at depth 12 with a 16 MB hash and evaluates the frozen models.
The neural option also runs the paired networks and evaluates the original
clock-aware blend. Omit it to evaluate the tree and logistic curves alone.

The driver checks the [model fingerprints](v5-freeze.json), reruns no
fitting steps and refuses to overwrite an existing December report. It
writes `data/v5/december-neural.json` or `data/v5/december.json`. Its
three-point calibration and ten-point disagreement checks reuse the
project's functions on the broader sample. Keep this report separate from
the historical release gates, which have a different sample design.
There is no scheduled job.

## Rebuild the experiments

The original caches are local. A fresh clone can build and test the app
and run the Python tests without them. Reproducing training requires
the nine `data/games_v4` and `data/rows_v4` files at phase 0.375, the v3.4
and v2 reports named in the freeze file, and the prior Chess.com archives,
stratified player splits, pregame ratings and scored games under
`data/chesscom`. The new sample and search caches live in `data/v5`.
Keep raw player archives private. Preserve the original frozen model
before experimenting with other training runs.

Use the [Stockfish 16 release](https://github.com/official-stockfish/Stockfish/releases/tag/sf_16)
with its default `nn-5af11540bbfe.nnue` network at
`data/v5/Stockfish-sf_16/src/stockfish`. The human-move study also needs
the project's Maia weights and Lc0. For the neural experiments I used
ONNX Runtime 1.32.0, the [research encoder](https://github.com/Prof-it/temporal-chess-model)
under `data/v5/temporal-chess-model-main`, and the
[matched one-million-step checkpoints](https://huggingface.co/holymolyyy/temporal-chess-model/tree/main/weights)
named `marvin_23m_cond_1M.onnx` and `marvin_23m_blind_1M.onnx` saved as
`data/v5/cond.onnx` and `data/v5/blind.onnx`. The inference script checks
the encoder and both weight files against their SHA-256 digests.

### Sample and score

```sh
python research/scripts/sample_v5.py collect 2026-04 2026-07 2026-11 --per-window 250
python research/scripts/sample_v5.py score 2026-04 2026-07 2026-11 --per-window 150
python research/scripts/opening_v5.py
python research/scripts/v5_rows.py tagged fit test 2026-04 2026-07 2026-11

python research/scripts/fresh_chesscom_v5.py reserve
python research/scripts/collect_chesscom.py pregame data/v5/fresh.jsonl --out data/v5/pregame.json
python research/scripts/fresh_chesscom_v5.py prepare
python research/scripts/sample_v5.py score fresh --per-window 100 --depth 12 --hash-mb 16
python research/scripts/v5_rows.py fresh --source d12-single-h16-n100

python research/scripts/sample_v5.py score 2026-11 --per-window 7 --depth 12 --hash-mb 16
python research/scripts/v5_rows.py 2026-11 --source d12-single-h16-n7
for side in white black
do
  python research/scripts/sample_v5.py score 2026-11 --per-window 1 --depth 12 --hash-mb 16 --review "$side"
  python research/scripts/v5_rows.py 2026-11 --source "d12-$side-h16-n1"
done
for settings in 8-2 8-16 12-16
do
  depth=${settings%-*}
  hash_mb=${settings#*-}
  python research/scripts/sample_v5.py score 2026-11 --per-window 40 --offset 150 --depth "$depth" --hash-mb "$hash_mb"
  python research/scripts/v5_rows.py 2026-11 --source "d$depth-single-h$hash_mb-n40-o150"
done
python research/scripts/sample_v5.py score 2026-04 2026-07 --per-window 20 --depth 12 --hash-mb 16
python research/scripts/v5_rows.py 2026-04 2026-07 --source d12-single-h16-n20
```

The 100-game cap for fresh Chess.com shards exceeds the number of eligible
games in each. The same game ID and ply always identify the same sampled
position across searches. An explicit offset keeps the repeat sample
disjoint from the first November sample.

### Fit and measure

```sh
python research/scripts/fit_v5.py --output data/v5/refit.json
python research/scripts/generate_v5_goldens.py
python research/scripts/player_v5.py
python research/scripts/human_v5.py
python research/scripts/temporal_v5.py
python research/scripts/temporal_v5.py --months 2026-11 --stride 1 --prefix full
python research/scripts/temporal_v5.py --months fresh --source d12-single-h16-n100 --stride 1 --prefix neural-d12
python research/scripts/temporal_v5.py --months 2026-11 --source d12-single-h16-n40-o150 --stride 1 --prefix neural-d12
python research/scripts/temporal_v5.py --months 2026-04 2026-07 --source d12-single-h16-n20 --stride 1 --prefix neural-train12
python research/scripts/validate_v5.py d8-single-h2-n150-2026-11 chess-test \
  d12-single-h16-n7-2026-11 d12-white-h16-n1-2026-11 d12-black-h16-n1-2026-11 \
  d12-single-h16-n100-fresh d12-single-h16-n40-o150-2026-11 neural human \
  neural-d12-fresh neural-d12-2026-11 --out data/v5/results.json
python research/scripts/depth_v5.py
```

The separate refit leaves the frozen app model untouched. Goldens and
comparisons use the exported model by default. The main report, depth
comparisons, player tests and rehearsal correspond to the `comparison`,
`depth`, `player_history` and `november_rehearsal` sections of the
[results file](v5-results.json). The last section comes from the
rehearsal's `broader_sample` field.

### Automated checks

```sh
python -m pytest research/tests
ruff check research
(cd app && npm test -- --maxWorkers=2)
(cd app && npm run build)
(cd app && VITE_SWINDLEFISH_CURVE=v5 npm run build)
```
