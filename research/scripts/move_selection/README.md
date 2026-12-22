# Move selection

These studies asked whether a player in a lost position could improve
their chances by choosing a different move from Stockfish's first choice.
Read the [findings](../../../docs/research-closure.md) with the
[ranking correction](../../../docs/decisions/024-divergence-flag-read-maia-not-stockfish.md).

Run commands from the repository root after the
[Python setup](../../../README.md#research-setup). To check the code
without game archives or engines, run
`uv run --frozen --extra dev python -m pytest research/tests/move_selection`.

## Choose a sample

- For reply prediction, [extract_moves.py](../extract_moves.py) writes
  `data/moves.parquet`. [Fit the temperature](fit_temperature.py) before
  [checking calibration](calibrate_replies.py). The [Maia comparison](maia_delta.py)
  and [human bait rate](human_bait_rate.py) also read move samples.
- For ranking, [sample_swindles.py](sample_swindles.py) pairs escapes with
  losses of similar severity in `data/swindles.parquet`. Use
  `--regime secondary --out data/swindles_secondary.parquet` for short clocks.
  Both samplers accept `--source` with a local Lichess PGN in Zstandard format.
  Otherwise they stream a monthly archive.

## Check a ranking

With `stockfish` on your PATH and the paired sample available, check how
often the move played appears among Stockfish's candidates. Pick a fresh
`--out` path to keep an earlier report.

```sh
uv run --frozen --extra dev python research/scripts/candidate_coverage.py \
    --limit 20 --out data/coverage-check.json
```

The [coverage command](../candidate_coverage.py) stays at its original
path because the [private study](../../../docs/candidate-reproduction.md)
checks the name and contents of every `research/scripts/candidate_*.py` file.
If it reports a missing sample, use [sample_swindles.py](sample_swindles.py)
in this directory.

The [ranking comparison](validate_scoring.py), [score breakdown](decompose_score.py),
[clock controls](baseline_features.py), [temperature sweep](temperature_sweep.py)
and [reply width comparison](trap_support.py) also need `data/winprob_fit.json`.
Build it with [extract_dataset.py](../extract_dataset.py) and
[fit_winprob.py](../fit_winprob.py). The sweep also reads the move sample.

## Check a trap

To probe four escapes and four controls at low depth, run

```sh
uv run --frozen --extra dev python research/scripts/move_selection/trap_probe.py \
    --limit 4 --depth 3 --out data/trap-check.json
```

Use the original `data/trap_probe.json` for the published comparisons.
Pass it with `--probe` to [compare search depths](depth2_sanity.py)
or [measure the predicted reply](trap_weight_diagnostic.py). The depth
comparison needs the fitted curve. Maia runs require `lc0` and the
[original weights](../fetch_maia.py).
