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

## Checking the v3.4 predictions

The app test reads [one column per field](../app/src/model/fixtures/goldensV34.json)
for all 12,375 cases. A fresh checkout runs the test without Python,
training data or a second copy of the fixture. To reproduce the
compact file from the original fit, run
`python research/scripts/generate_winprob_goldens.py --v34 data/v34_report.json`
in the research environment.

The [December grading study](grading.md#reproduction) recorded the
earlier row format. Before reproducing that study, run
`python research/scripts/generate_winprob_goldens.py --restore-v34`.
It reconstructs the old file locally and checks the original checksum
before writing. It refuses to overwrite a different file.
The older v2 fixture remains at its original path for the app tests
and the Brilliant label audit.
