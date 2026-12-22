# Which files belong in Git?

Keep the files needed to build the public app, run tests offline and
check a published claim. Keep individual games and private trial assets
local.

| Artifact | Where it belongs |
|---|---|
| Exported app models and Python reference cases | Track the exports used by the app and its tests. Include the generator with any format change. |
| Study protocols, selections and checksum manifests | Track the originals. A formatting change can invalidate a frozen comparison. |
| Aggregate measurements | Keep the reports cited in the study or read by another experiment. Publish the reproduction steps alongside them. |
| Downloaded games, player records, engine searches, per-game reviews and training checkpoints | Keep under `data/`. Publish counts and summary statistics. |
| Third-party engines and private Maia networks | Keep under `engines/` or `data/`. Follow the [local setup](v62-maia.md#local-setup). |

## Which files does a model change affect?

The build includes several score models. The browser
[loads the v4 trees](../app/src/model/winprob.ts) only when you select v4.
The golden files let tests compare browser predictions with Python
offline. The [v6.1 tests](../app/src/model/forecastV61.test.ts) use v5
games and v6 risk estimates alongside v6.1 scores. Keep those earlier
cases when updating the newer model.

| Files under [app/src/model](../app/src/model/) | Reader and reproduction steps |
| --- | --- |
| v2 and v3.4 scores and feature cases | [Model tests](../app/README.md#verification) and [prediction fixtures](#checking-the-v2-and-v34-predictions) |
| `modelV4.json` and `goldensV4.json` | [Game replay test](../app/src/model/winprobV4.test.ts) and [tree exporter](../research/scripts/generate_v4_goldens.py) |
| v5, v6 and v6.1 forecasts | [Score loader](../app/src/model/forecastV5.ts) and fits for [v5](v5-reproduction.md), [v6](v6-reproduction.md) and [v6.1](v61-reproduction.md) |
| `modelMistake*.json` | [Mistake estimates](../app/src/model/mistake.ts) use [separate classical and NNUE fits](v6-reproduction.md#reproduce-both-mistake-fits) |
| `modelClockV62.json` and `goldensClockV62.json` | [Clock test](../app/src/model/clockV62.test.ts) and [short-clock fit](v62-clock.md#reproduction) |
| `human*.json` and `maiaRisk*.json` | [Compact move predictor](v62-human.md#reproduce) and [browser trial exports](v62-reproduction.md#check-the-inputs) |

The [Python move predictor](../research/swindlefish/winprob/policy_v61.py)
loads `policy_v61.json` beside its source. The [v6.1 fit](v61-reproduction.md#human-decisions-and-freeze)
and [validation script](../research/scripts/validate_v61.py) use that path.

The [private Maia-3 verifier](../research/scripts/candidate_verify.py)
includes every `research/scripts/candidate_*.py` path and its contents
in one checksum. Even the earlier [move coverage study](../research/scripts/candidate_coverage.py)
matches that pattern. Adding, moving or editing a matching file changes the checksum.

## Reviewing a report

The report formatter keeps related estimates and intervals on one line.
It only rewrites the seven named reports in
[compact_reports.py](../research/scripts/compact_reports.py).
It refuses to discard duplicate keys or round a recorded number.
Run these commands from the repository root.

```sh
python research/scripts/compact_reports.py --check
python -m json.tool docs/v6-results.json | less
```

Run `python research/scripts/compact_reports.py` after reproducing
the older replay or depth reports. Their original scoring scripts
are frozen. New reports can call `write_report` directly. Check the
resulting diff against the original measurements before committing.
GitHub can collapse generated files, and ordinary Git text diffs
remain available.

## Checking the v2 and v3.4 predictions

The app tests read [9,408 v2 predictions](../app/src/model/fixtures/goldens.json)
and [12,375 v3.4 predictions](../app/src/model/fixtures/goldensV34.json)
without Python or training data. Each field has its own array. The values
at the same index describe one case. The Brilliant label audit reads the
coefficients and intercept from the v2 fixture.

After a refit, use the [v2 export command](../app/README.md#verification)
or run
`python research/scripts/generate_winprob_goldens.py --v34 data/v34_report.json`
for v3.4. A repeat export keeps the recorded bytes when the model and inputs
match and each prediction differs by at most `1e-15`.

To reproduce the [December grading study](grading.md#reproduction), run
`python research/scripts/generate_winprob_goldens.py --restore-grading`
with the checked-in fixtures. Fresh calculations can differ in the last
decimal places. The command reconstructs the two original files locally,
checks both against the study's checksums and refuses to overwrite a
different file. The earlier `--restore-v34` command also restores both files.
