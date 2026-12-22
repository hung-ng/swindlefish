# Reproduce the December arenas, clock and compression tests

Start at the repository root. Read the [test plan](extension-protocol.md) and prepare the [private candidate](candidate-reproduction.md), including its replay and the earlier November clock panels. Use the same pinned Stockfish 16 binary, NNUE network, Maia files, Python 3.12.16 and Node 22.24.0. Keep game exports, private predictions, weights and compiled builds under the ignored `data` directory. Results and aggregate hashes go under `docs`.

## Verify the retained experiment

If the original local files are available, verify them at the
[original checkout path](candidate-reproduction.md#moving-a-checkout)
before rerunning anything. The [manifest](extension-manifest.json)
includes machine-specific binary outputs and browser results.
Regeneration can change them. The offline tests work without the private files.

```sh
set -e
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1
export OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
.venv/bin/python -m pytest -ra research/tests/test_extension.py
.venv/bin/python research/scripts/grading_december.py verify
.venv/bin/python research/scripts/extension_verify.py
```

The [verifier](../research/scripts/extension_verify.py) also checks the original candidate and matches the browser summaries to the private measurements. After the separate [grading run](grading-december.md) completes, the same command verifies its sample hash and counts overlapping games by normalized ID. It never downloads or replaces grading games.

## Prepare a new run

Use the environment above and the candidate's export packages. The reference run used `data/v5/ort` for the extra Python dependencies. The app runs ONNX Runtime Web 1.22.0.

```sh
d=data/next/policy
m3=1e13597c42d4858b7cfd7cfdae01e297263364b2
uv pip install --cache-dir data/extension/cache --target data/extension/ort \
  --python .venv/bin/python --only-binary :all: --no-deps \
  onnxruntime==1.32.0 flatbuffers==26.12.11 packaging==26.4 protobuf==7.37.1
export PYTHONPATH=research:research/scripts:$d/lib:$d/maia3-$m3:data/candidate/export:data/extension/ort
```

Run the following in a fresh copy with the original candidate files. Scoring replaces the corresponding aggregate reports. Cached searches and predictions require matching inputs. The original [study hashes](extension-manifest.json) describe the retained run only.

```sh
.venv/bin/python research/scripts/extension_sample.py fetch
.venv/bin/python research/scripts/extension_sample.py search
.venv/bin/python research/scripts/extension_clocks.py
.venv/bin/python research/scripts/extension_scope.py
.venv/bin/python research/scripts/extension_pack.py
.venv/bin/python research/scripts/extension_compress.py november
.venv/bin/python research/scripts/extension_arena.py fetch
.venv/bin/python research/scripts/extension_arena.py search
.venv/bin/python research/scripts/extension_later.py
.venv/bin/python research/scripts/extension_compress.py december
(cd app && node extension/build.mjs dynamic8)
```

The [clock sampler](../research/scripts/extension_sample.py) uses phase 0.052941 and 2,000 games per window. The [fit](../research/scripts/extension_clocks.py) keeps the v6.1 calibrated logit at weight one. It adds one term per clock, each equal to its coefficient times `clip(1 - seconds / 10, 0, 1)`. The mover's coefficient must lie between −1 and zero. The opponent's must lie between zero and one. We used a penalty of 35 toward the previous coefficients and 70 toward the shared fit for each of six groups. The shared coefficients changed from −0.18224 and +0.15182 to −0.34616 and +0.38535. The [additional scope check](../research/scripts/extension_scope.py) reuses these fits.

The [arena collector](../research/scripts/extension_arena.py) pins nine event IDs and checks the tournament, month and time control. It excludes unfinished games, bots, missing ratings, incomplete clocks, Berserk and initial clock discrepancies over one second. Some games include an extra clock reading after the last move. The collector drops that reading and rounds centiseconds to the nearest second, rounding ties up. The [scorer](../research/scripts/extension_later.py) checks one event against PGN and reconstructs all selected decisions. Node receives pre-move features and search lines. The played move and independent judgment stay in Python.

The [exporter](../research/scripts/extension_pack.py) stores large matrices in half precision with a cast back to float, or as signed eight-bit weights with per-channel scales. The dynamic variant also converts supported matrix products to integer operations. Each network passes the ONNX checker. The [comparison](../research/scripts/extension_compress.py) runs WebAssembly on legal moves, checks probability mass and applies the same warning model to each result.

## Check the private app and measure the workers

The [build](../app/extension/build.mjs) writes `data/extension/build-dynamic8`. It substitutes the shared clock coefficients in memory after checking the previous values. The other supported arguments are `half` and `weight8`. The public app has no dependency on these builds.

1. From `app`, run `node extension/build.mjs dynamic8 smoke`. Open `/extension/review.html` on the printed loopback origin. Wait for the [review check](../app/extension/review.mjs) to report the Stockfish results, warning count, agreement of both review paths, clock correction and mate score. Stop the server.
2. From `app`, run `node extension/serve.mjs`. Open the loopback root on port 18742 in desktop Chrome and then in Safari on the iOS Simulator. Wait for 15 runs in each. The server prints a new local JSON path for each browser. Stop it after both records arrive.
3. From the repository root, run the command below with exactly one file per browser. If prior runs exist, pass the two new paths explicitly.

```sh
.venv/bin/python research/scripts/extension_browser.py \
  data/extension/desktop-*.json data/extension/ios-*.json
```

The [benchmark](../app/extension/bench.mjs) checks legal moves and probability mass on every response. The [summarizer](../research/scripts/extension_browser.py) checks the order of runs, repeated first choices, timing and memory measurements. It records cross-browser disagreements separately. The main [results](extension.md) explain which timings include startup and which memory allocations the probe can see.

## Retained results after review

We rebuilt the arena searches with checks for the engine, evaluator, search settings, selected games and output rows. We also repeated the November clock searches and checked both development archives against the metadata saved with their tables. All arena moves and judgments and the clock estimates matched the earlier run.

The private app now keeps revisited openings in the cache. Replaying the corrected app reproduced the original November and December predictions byte for byte. We checked the six compressed prediction files against their original combined digest before adding individual checksums. The recorded browser timings and simulator review predate the change to cache eviction. The worker benchmark measures inference directly and bypasses that cache.
