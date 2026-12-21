# Full Maia in a browser

A browser worker ran all nine [Maia networks](https://github.com/CSSLab/maia-chess)
and picked the same move as Lc0 in all 3,208 checks. I would load the
nearest band on demand and keep that session warm. Fetching every band
up front would cost about 26 MB with gzip. The first band and runtime
together cost about 5.4 MB.

These [measurements](v62-maia.json) cover the standalone worker. They
exclude Stockfish analysis, mistake grading, rendering and the app's
worker queue. The October sample cannot establish how Maia compares
with the [compact predictor](v62-human.md) on other games or with a
different set of candidate moves.

## Local setup

Start in the repository root with the project Python environment, app
dependencies and Lc0 0.32.1 installed. The conversion needs all nine
local `engines/weights/maia-*.pb.gz` files. The project's
[weight fetcher](../research/scripts/fetch_maia.py) can retrieve
missing files. No game data is needed for a local build.

```sh
mkdir -p data/v62/maia
npm install --prefix data/v62/maia --ignore-scripts --no-package-lock onnxruntime-web@1.22.0
.venv/bin/python research/scripts/maia_v62.py models
```

This writes one float32 ONNX file per band under `data/v62/maia/`.
Keep the weights, converted models and any build containing them local.
The app's opt-in setting is `VITE_SWINDLEFISH_POLICY=maia`. The worker
needs `ort.wasm.min.mjs`, `ort-wasm-simd-threaded.mjs` and
`ort-wasm-simd-threaded.wasm` from the same installed version of
[ONNX Runtime Web](https://onnxruntime.ai/docs/tutorials/web/deploy.html).

## What the worker predicts

The [encoder](../research/scripts/maia_v62.mjs) takes a chess.js board.
It follows [Lc0's classical 112-plane input and move numbering](https://github.com/LeelaChessZero/lc0/blob/v0.32.1/src/neural/encoder.cc).
The reference engine receives one FEN, so both sides use Lc0's
`fen_only` history padding. At the starting board, earlier positions
are empty. Elsewhere, they repeat the supplied board. When en passant
is legal, they put the pawn back on its earlier square.

`nearestBand(elo)` chooses 1100 to 1900 in steps of 100, breaking ties
downward. For a given session, `await maiaPolicy(ort, session, board)`
returns UCI moves and probabilities for all legal moves. It returns an
empty object if there are none. `maiaBatch(ort, session, boards)`
preserves board order. Use one rating band per batch. The worker extracts
the policy logits and normalizes over legal moves. It does no tree search.
The network has no clock or opponent rating input.

## Reference checks

I used one position per game from all eight October 2026
[decision shards](../research/scripts/mistake_rows.py). Eight more
positions cover the opening, both colors castling, en passant,
promotions with and without capture, and a forced reply. Only FEN and
the rating of the player to move went to the browser.

For each position, the [reference](../research/swindlefish/engines/maia.py)
reset Lc0, used one Eigen thread, set policy temperature to 1 and read
the move priors after `go nodes 1`. A second comparison ran native ONNX
Runtime 1.32.0 on the same JavaScript planes and legal move indices as
the browser. It checks the runtime separately from the encoder.

Both comparisons matched the legal moves and the first choice on all
3,208 boards. Across 99,831 legal moves, the largest absolute probability
difference was 0.000920 against Lc0 and 0.00000359 against native ONNX.
Lc0 [stores rounded priors](https://github.com/LeelaChessZero/lc0/blob/v0.32.1/src/search/classic/node.cc#L149)
and prints move percentages with two decimal places. This comparison
does not isolate every source of numerical error.

| Reference | Mean total variation | Worst total variation |
| --- | ---: | ---: |
| Lc0 0.32.1 Eigen | 0.000760 | 0.001425 |
| Native ONNX Runtime | 0.000000867 | 0.000003594 |

Total variation is half the sum of absolute probability differences
across a board's legal moves.

## How often Maia predicted the human move

Each of the 3,200 October games counts once. Both variants scored the
entire legal move set. The fixed model uses Maia 1500 for everyone.
The nearest band picked the played move first in 1,489 games, 11 more
than the fixed model. All three paired intervals include zero.

| Measure | Fixed 1500 | Nearest band | Nearest minus fixed, 95% interval |
| --- | ---: | ---: | ---: |
| First choice matched | 46.19% | 46.53% | −0.91 to +1.59 percentage points |
| Move log loss, nats | 1.68980 | 1.67748 | −0.03081 to +0.00618 |
| Multiclass Brier score | 0.67843 | 0.67637 | −0.00844 to +0.00432 |

The intervals use the mean within-game difference plus or minus 1.96
standard errors. The Brier score sums squared errors over legal moves.
The eight constructed positions contribute only to the reference checks
and runtime measurements.

## Latency and downloads

Chrome 158 on a shared Apple M4 Mac ran ONNX Runtime Web 1.22.0 with
one WASM thread in a worker. The first session took 111.6 ms to load
from loopback and 126.0 ms through its first prediction. The timer
started after the worker imported the JavaScript and read the cases.
Later sessions loaded in 8.7 to 18.4 ms. Those figures exclude internet
download time.

The worker ran 6,078 predictions, reusing the fixed prediction when
the nearest band was 1500. After excluding each band's first call,
6,069 predictions took a median 2.9 ms, 3.8 ms at the 90th percentile
and 4.8 ms at the 99th. Timing includes FEN parsing, legal move
generation, encoding, inference and normalization.

For a separate timing check, 29 of 32 evenly spaced roots had at least
20 legal moves. I took the first 20 in chess.js order and evaluated the
resulting positions with Maia 1500. One batch took a median 61.8 ms
against 63.1 ms for 20 separate calls, with identical probabilities.
There is little reason to delay an individual request to fill a batch.

| Asset | Raw bytes | Gzip bytes |
| --- | ---: | ---: |
| ONNX Runtime Web modules and WASM | 11,279,369 | 2,902,606 |
| Maia 1500 | 3,483,882 | 2,472,839 |
| All nine Maia models | 31,354,938 | 22,716,872 |

The sizes use gzip level 6 and exclude chess.js and app code. The local
test server transferred uncompressed files.

## Reproduce the benchmark

Use the local setup above and the eight
`data/v6/mistakes/test-2026-10-*.jsonl` files from the
[v6 study](v6-reproduction.md). Run from the repository root.

```sh
node --test research/tests/maia_v62.test.mjs
.venv/bin/python -m pytest research/tests/test_maia_v62.py
.venv/bin/python research/scripts/maia_v62.py prepare
.venv/bin/python research/scripts/maia_v62.py serve --run replay
```

Open the printed loopback address in a private tab on the same machine.
Wait for the saved prediction count, then close that tab. The server
stops after receiving the result or after four minutes. Choose a new
run name for each attempt. The server exposes only the listed runtime
assets, models, test scripts and inputs.

```sh
.venv/bin/python research/scripts/score_maia_v62.py --run replay
```

Add `--native` to include the native runtime check when the Python
environment has `onnxruntime==1.32.0` and Node is available. The
[scorer](../research/scripts/score_maia_v62.py) checks file hashes,
pairing, legal moves and probability sums. It writes the report beside
the local run. Keep raw predictions, references and private inputs in
the ignored data directory.
