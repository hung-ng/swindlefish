# Reproducing the human move study

Start at the repository root with Python 3.12, the project's locked
development environment, Node 22 and the app dependencies. Keep the new
models, Python wheels and per-position outputs under `data/next/policy`.

## Existing inputs

Use the [v6 archive windows](v6-reproduction.md) for September and
October 2026, including the eight `test-2026-10-*.jsonl` files from
`mistake_rows.py test`. The November inputs are the [v6.1 archive
windows](v61-reproduction.md) and the [grading searches](grading.md)
under `data/grading/november`. The study reads these inputs without
running any Stockfish searches.

The [Maia setup](v62-maia.md#local-setup) provides all nine original
ONNX networks and ONNX Runtime Web 1.22.0. The cross-check also reads
`data/v62/maia/reference.json` from the [Lc0 comparison](v62-maia.md#reproduce-the-benchmark).
Use existing caches if available.

## Official models

These downloads pin the [Maia-2 source](https://github.com/CSSLab/maia2/tree/f2a55e6d616907c092aad73cde7db9fbcb863515)
and the [Maia-3 source](https://github.com/CSSLab/maia3/tree/1e13597c42d4858b7cfd7cfdae01e297263364b2).
Check both archives before importing the packages. The loader checks
the [Maia-2 weight hashes](https://github.com/CSSLab/maia2/blob/f2a55e6d616907c092aad73cde7db9fbcb863515/maia2/model.py)
and the [Maia-3 checkpoint](https://huggingface.co/UofTCSSLab/Maia3-5M/tree/b6559de2398d7140b985f28fd2c19fb5e47ddabe)
against recorded SHA-256 values before loading tensors with
`weights_only=True`. Missing and unexpected network keys are errors.

```sh
set -e
d=data/next/policy
m2=f2a55e6d616907c092aad73cde7db9fbcb863515
m3=1e13597c42d4858b7cfd7cfdae01e297263364b2
mkdir -p "$d"
(
  cd "$d"
  curl -fsSL "https://codeload.github.com/CSSLab/maia2/tar.gz/$m2" -o maia2.tar.gz
  curl -fsSL "https://codeload.github.com/CSSLab/maia3/tar.gz/$m3" -o maia3.tar.gz
  shasum -a 256 -c <<'SUMS'
ad54dffdd98b9529f04650b95d112e4e91edbaee951d4a625ab580fd422c4a2a  maia2.tar.gz
774c363dd2f2d10d6996ef5ef0bdba473ae769a79e442132bd82d0e999b7b488  maia3.tar.gz
SUMS
  tar -xzf maia2.tar.gz
  tar -xzf maia3.tar.gz
  url='https://drive.usercontent.google.com/download?export=download&confirm=t&id='
  curl -fsSL "${url}1X-Z4J3PX3MQFJoa8gRt3aL8CIH0PWoyt" -o blitz_model.pt
  curl -fsSL "${url}1gbC1-c7c0EQOPPAVpGWubezeEW8grVwc" -o rapid_model.pt
  curl -fsSL 'https://huggingface.co/UofTCSSLab/Maia3-5M/resolve/b6559de2398d7140b985f28fd2c19fb5e47ddabe/maia3-5m.pt' -o maia3-5m.pt
)
uv pip install --cache-dir "$d/uv" --target "$d/lib" --python .venv/bin/python \
  --only-binary :all: torch==2.11.0
uv pip install --cache-dir "$d/uv" --target "$d/lib" --python .venv/bin/python \
  --only-binary :all: --no-deps einops==0.8.0 pandas==2.2.3 pyyaml==6.0.2 \
  pyzstd==0.19.1 tqdm==4.66.3 python-dateutil==2.9.0.post0 six==1.17.0 \
  pytz==2025.2 backports.zstd==1.2.0
```

## Run and verify

Continue in the same shell. The first two checks use the ordinary
development environment. The reference comparison requires all three
Maia versions. To resume inference, pass `--models` and `--splits` to
`next_policy_models.py` with just the missing names.

```sh
export OMP_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
.venv/bin/python -m pytest -ra research/tests/test_next_policy.py
.venv/bin/ruff check research/scripts/next_policy*.py research/tests/test_next_policy.py
export PYTHONPATH=research:research/scripts:$d/lib:$d/maia3-$m3:$d/maia2-$m2
.venv/bin/python research/scripts/next_policy_data.py
.venv/bin/python research/scripts/next_policy_models.py
.venv/bin/python research/scripts/next_policy_check.py
.venv/bin/python research/scripts/next_policy_clock.py
.venv/bin/python research/scripts/next_policy.py
.venv/bin/python research/scripts/next_policy_verify.py
```

The clock script trains only on September. The scorer evaluates
October and then November, and writes [aggregate results](next-policy.json). The input
digests cover game identifiers, board histories, both clocks and
ratings, all legal moves, the played moves and ordered candidate
lists. Model outputs carry the input digest. The scorer checks it and
rejects missing or invalid probability mass. Hardware and library
differences can affect close ranks and the last digits.

The scorer sorts tied neural probabilities by UCI move. It leaves
Stockfish's order intact. `game` gives each represented game equal
weight and `turn` counts each selected decision equally. The
`restricted` fields rank policies inside the Stockfish list.
`confidence` averages the first choice's probability. `nll` averages
negative log probability with a floor of 1e-8 on the played move.
`floored` counts those cases and `brier` sums squared errors over
legal moves before averaging. Each `paired` array lists the estimate,
lower endpoint and upper endpoint. Accuracy values are fractions.

## What the verifier covers

Run `next_policy_verify.py` alone to check existing files without
running inference. We recorded the [manifest](next-policy-manifest.json)
after the study. It ties the local source files, model weights, inputs,
predictions and parity results to the published aggregate. The November
search entry hashes the concatenated lowercase SHA-256 digests of the
2,000 grading files in numeric order. The scorer checks these files
before scoring and checks its output digest before writing.

The check requires identical files. It cannot reconstruct the software
or hardware in use when a prediction was made. September and October
neural predictions used the same batch function as November. During
the run we replaced October's initial Lc0 benchmark with the app's
ONNX runtime and compared their rankings. The manifest covers the
retained ONNX output and the earlier Lc0 reference dataset. It does
not pin every transitive Python dependency. On another machine, keep
the original files separate if regenerating predictions.
