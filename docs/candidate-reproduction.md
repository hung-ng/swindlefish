# Reproduce the private Maia-3 comparison

Use the repository root and the [November environment](next-reproduction.md). We used Python 3.12.16, Node 22.24.0, Vite 8.2.1 and ONNX Runtime Web 1.22.0. Keep the downloaded weights, game records and compiled assets local. Only aggregate measurements and file hashes belong in the public repository.

## Build the private app

Prepare the [original Maia files](v62-maia.md#local-setup) and the [Maia-3 source, checkpoint and Python packages](next-policy-reproduction.md#official-models). The candidate uses the 5M checkpoint with PyTorch 2.11.0. Skip the Maia-2 downloads if you only need the candidate. Install the app dependencies from its lockfile. Extra export dependencies stay outside the shared virtual environment.

```sh
set -e
d=data/next/policy
m3=1e13597c42d4858b7cfd7cfdae01e297263364b2
uv pip install --cache-dir data/candidate/cache --target data/candidate/export \
  --python .venv/bin/python --only-binary :all: --no-deps \
  onnx==1.19.1 ml_dtypes==0.5.3 protobuf==7.37.1
export PYTHONPATH=research:research/scripts:$d/lib:$d/maia3-$m3:data/candidate/export
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python research/scripts/candidate_export.py
(
  cd app
  node_modules/.bin/tsc -b
  npm test -- candidate
  node candidate/build.mjs
)
```

The recorded run used the identical protobuf version from the existing `data/v5/ort` cache. The [exporter](../research/scripts/candidate_export.py) expresses RMS normalization with basic tensor operations because the opset 17 exporter lacks a direct mapping. The input has 96 features per square. The upstream model discards its additional time label. The exporter checks the network structure and the scorer checks the resulting probabilities.

The output is `data/candidate/build`. The [build script](../app/candidate/build.mjs) applies the score correction and the two review entry points in memory. It requires each source expression to occur exactly once. Update the integration and repeat the checks if the frozen source changes. The regular app builds do not import the candidate. The benchmark uses a separate directory and serves only its own assets and anonymous board cases.

## Replay the study

The overlap checks require the [November v5 raw sample](v5-reproduction.md), the [September and October v6 windows](v6-reproduction.md), the [November v6.1 windows](v61-reproduction.md) and the [earlier clock sample](next-reproduction.md#scores-and-clocks). Use the pinned Stockfish 16 binary and [NNUE network](depth11-reproduction.md). Run the following in the same shell. Skip the fetch step when the eight candidate windows are already present.

```sh
.venv/bin/python research/scripts/candidate_sample.py fetch
.venv/bin/python research/scripts/candidate_sample.py search
.venv/bin/python research/scripts/candidate_replay.py
.venv/bin/python research/scripts/candidate_score.py
.venv/bin/python research/scripts/grading_december.py verify
```

The [sampler](../research/scripts/candidate_sample.py) clears the classical search hash for each decision and resets MultiPV to one for clock inputs. A separate process judges played moves with NNUE. The [replay](../research/scripts/candidate_replay.py) checks the exact roster, turns and pre-move positions. It passes the model features and candidate evaluations to [Node](../app/candidate/score.mjs). The move played, identities, game outcome and adjudication stay in Python. The [scorer](../research/scripts/candidate_score.py) compares the original trial and the candidate on paired games. It also repeats the earlier fixed warning controls and checks a subset without recurring players. These last comparisons are exploratory.

## Browser measurements and checks

From `app`, run `node candidate/build.mjs bench` and open `/candidate/bench.html` on the printed loopback origin. Wait for the JSON to include the review result or an error and stop the server afterward. [Recorded measurements](candidate-browser.json) round times to three decimals. The [probe](../app/candidate/probe.mjs) observes WebAssembly memory construction only during benchmarking. The static private app contains neither the probe nor the benchmark positions.

From the root, run the offline unit tests and check the original artifacts with the commands below.

```sh
.venv/bin/python -m pytest -ra research/tests/test_candidate.py
.venv/bin/python research/scripts/candidate_verify.py
```

The [verifier](../research/scripts/candidate_verify.py) checks the reports,
retained inputs, predictions, private build and separation from the public
output against the [manifest](candidate-manifest.json). The
[December grading check](grading-december.md) runs independently.

## Moving a checkout

Verify the original private files at the original checkout path before
moving them. All eight search records include the absolute path to
[`candidate_sample.py`](../research/scripts/candidate_sample.py).
Copying the files to a different directory changes the expected path
even on the same machine. The extension verifier checks these records too.

For a new run elsewhere, start with a fresh output directory and keep
the original records intact. Rebuilt networks, browser timings and
binary files can differ across environments.
