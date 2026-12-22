# Reproducing the November follow-ups

Run from the repository root with the [prediction fixtures and report tools](artifacts.md) available. The studies write aggregates under `docs/` and keep individual games and downloaded models under ignored directories. Use a separate copy for a fresh rebuild. The earlier training instructions can replace model files. The commands below take the frozen exports as inputs.

We used Python 3.12.16, NumPy 2.5.1, Polars 1.43.1 and scikit-learn 1.9.0. The neural experiment needs scikit-learn 1.7 or later for weighted incremental fitting. Use the locked environment for the recorded versions.

```sh
uv sync --frozen --extra dev
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OMP_WAIT_POLICY=PASSIVE KMP_BLOCKTIME=0
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
export MKL_NUM_THREADS=1 LOKY_MAX_CPU_COUNT=1
python research/scripts/generate_winprob_goldens.py --restore-grading
python research/scripts/grading_december.py verify
```

The restore step reconstructs the v2 and v3.4 fixtures for the original grading manifest. The verification command checks the earlier freeze. None of the new studies requires any December games.

## Inputs and comparisons

The [v6.1 instructions](v61-reproduction.md) describe the Lichess windows, Stockfish 16 binary, Maia weights, Lc0 and classical caches. Use the [clock panel](v62-clock.md#reproduction) for the earlier under-three-second rows and the [grading replay](grading.md#reproduction) for the recorded candidate lists and trial warnings. The [NNUE comparison](depth11-reproduction.md) specifies the Stockfish network. Keep the downloaded games and intermediate fits local. Review the [artifact guide](artifacts.md) before sharing a report.

[Paired comparisons](../research/scripts/next_score.py) award a half-point for a draw. We compute the change in natural-log loss on identical turns. Negative favors the candidate. By default each game contributes equally, averaging its selected turns first. The nested `turn` comparison weights turns equally. Both use 1.96 standard errors with contributions summed within each game. They treat the fitted forecasts as fixed. They do not adjust for selecting a follow-up after examining earlier results.

The `worst_decile` fields measure absolute error on the 0 to 1 scale in ten equal-count groups sorted by forecast, with the comparison's weights within each group. The separate `worst_pp` follows the [grading convention](../research/scripts/grading_calibration.py). It uses every turn equally and groups tied forecasts together at quantile boundaries, in percentage points. These quantities can differ when forecasts tie. Where present, player intervals sum centered loss contributions over each account in either color and subtract the contribution of each unordered pair to avoid counting rematches twice.

## Scores and clocks

The [initial plan](next-protocol.md) and [follow-up choices](next-followup.md) identify the samples. The fetch command uses eight byte ranges of the [November 2026 Lichess archive](https://database.lichess.org/). The narrower rule reads its two coefficients from the first run.

```sh
python research/scripts/followups/next_neural.py
python research/scripts/next_time.py
python research/scripts/next_fresh_sample.py fetch
python research/scripts/next_fresh_sample.py search
python research/scripts/next_fresh.py
python research/scripts/next_clock_scope.py
```

## Human choices and mistakes

The [move study](next-policy-reproduction.md) has its own dependencies and reference checks. Prepare its inputs and forecasts before running the following commands. The separate warning fit reuses the independent labels. The final command for the original tree requires the same Lc0 build as collection. For Maia-3 collection, use the extra Python paths in the move study.

```sh
python research/scripts/followups/next_traps.py
python research/scripts/next_mistakes.py
python research/scripts/next_judge.py
python research/scripts/next_warning.py
python research/scripts/next_lines.py collect
python research/scripts/next_lines.py score
python research/scripts/next_lines3.py collect
python research/scripts/next_lines3.py score
```

The last four commands start with the September, October and November `data/v61/pairs` files. They expand the selected branches once, retain the replies and their scores, then change the probability weights. A different version of the engine, network or inference code can change the result. Use an empty study cache when changing inputs.

## Chess.com

An exact rerun needs the original [ADR 026](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md) archives, including usernames and historical API responses. The public repository excludes those records. Recollecting the same number of games today cannot reproduce the same sample. See the [v5 setup](v5-reproduction.md) for earlier artifacts.

Under `data/chesscom` the inputs are the `strat_seed`, `strat_opp`, `all_seed_games` and `opp_games` JSONL files, `player_split.json`, `pregame.json`, `pregame.archives.jsonl`, and the historical `scored*` and `rows*` Parquet directories. Also supply `data/v34_report.json`, `data/v5/chess-fit.parquet` and the Stockfish 16 binary. Search uses the historical moves and clocks only. The comparison reads the historical evaluations separately.

```sh
python research/scripts/next_chesscom_search.py --workers 5
python research/scripts/followups/next_chesscom_check.py
python research/scripts/next_profiles.py
python research/scripts/followups/next_chesscom.py
python research/scripts/followups/next_reserve.py
```

The first command verifies a manifest and each 50-game shard on resume. The second replays all PGNs and checks two positions per shard using python-chess as a separate UCI client. The profile step cuts each same-class history at the UTC start time. The scoring step verifies the fitting roster against the earlier Chess.com calibration games. The last step uses the separate v5 files `fresh.jsonl`, `pregame.archives.jsonl` and the roster in `d12-single-h16-n100-fresh.parquet`. It evaluates the saved coefficients without fitting them again.

## Separate studies and offline checks

See [human moves](next-policy-reproduction.md), [adaptive allocation](next-adaptive.md) and [tablebase endings](next-endgame.md) for the independent samples and their commands. The Python tests below run without the downloaded study archives.

```sh
python -m pytest -ra
ruff check research
ruff format --check research/scripts/next_*.py research/scripts/followups/next_*.py research/tests/test_next_*.py
node --check research/scripts/next_policy_maia.mjs
python research/scripts/compact_reports.py --check
```
