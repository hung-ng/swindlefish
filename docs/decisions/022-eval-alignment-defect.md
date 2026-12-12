# 022 — The fitting rows carried the eval after the move being played

**Date:** 2026-12-11
**Status:** proposed
**Affects:** [ADR 001](001-winprob-model-family.md) and [ADR 018](018-curve-features-v2.md),
whose held-out numbers were measured on misaligned rows. The model family and feature
reasoning stand; the numbers do not.

## Context

Lichess writes each `[%eval]` in the comment *after* its move, so move N's comment
holds the eval of the position after move N. `extract_positions` paired that eval
with the position *before* move N, together with the mover's pre-move clock. Every
fitting row therefore told the curve how good the position would be after the move the
player was about to make.

Game 1 of `data/narrowness_sample.parquet` shows it. The row before Black's 2...b6
carries −153 for Black. Stockfish rates that row's FEN at about −31.

The app aligns evals correctly. In `app/src/review`, state *i* is the position after
move *i*, and its eval comes from the comment written at that state. So production
reads the curve with decision-time evals, while the curve was fitted on post-move
evals.

## What was measured

3.94M rows of the 2025-01 corpus, held out by game. The row count is below the
4,000,017 corpus because a row needs the preceding comment's eval.

| Coefficients | Evals | Held-out log-loss | Worst calibration decile |
|---|---|---:|---:|
| shipped (ADR 018) | post-move, as trained | 0.57314 | 1.25pp |
| shipped (ADR 018) | decision-time, as served | 0.58242 | **4.35pp** |
| refit on decision-time | decision-time | 0.58002 | 1.44pp |

Served as the app serves it, the shipped curve fails the 3pp calibration bar. It reads
about **+3.8pp too high** for the side to move across ratings and clocks. The direction
follows from the defect: a played move loses eval on average, so post-move evals sit
below decision-time evals for the mover, and the curve learned a higher outcome for any
given eval.

Move grading mostly cancels the bias, because a grade subtracts two curve readings
that carry the same offset. Absolute readings, the eval bar, and anything shown as a
single percentage do not.

Narrowness `k` remains null on decision-time evals, so ADR 020 stands.

### Reproduction with the fixed extractor (Plan 001 step 1)

Re-running this ADR's own procedure on the old corpus gives the same numbers exactly:
0.58242 and 0.58002, with 4.35pp and 1.44pp. Re-extracting 2025-01 with the fixed
extractor (4,000,009 rows, 62,854 games) and scoring on that corpus's own seed-0 split
gives different absolute numbers:

| Coefficients | ADR 022 | Fixed extractor | Difference |
|---|---:|---:|---:|
| shipped, served at decision time | 0.58242 | 0.57650 (4.31pp) | −0.00592 |
| refit on decision-time evals | 0.58002 | 0.57426 (1.87pp) | −0.00576 |

**Plan 001's step 1 check failed as written.** It asked for both numbers within
±0.0005. The gap has two measured causes, and neither is an error in this ADR:

1. **New rows, −0.0023.** The fixed extractor emits 17,845 rows the old realignment
   could not: the last position of a game, with a mate to play. The mating move's
   comment carries no eval, so the old corpus had no row to shift. Every one is a
   mate row, and they score 0.077 log-loss each. On the 61,874 games present in both
   corpora, scored on the same held-out games, the two corpora agree once those rows
   are removed: 0.582325 against 0.58233. These positions are real and the app reads
   them, so they stay.
2. **Split draw, about −0.0035.** The filters renumber games, so seed 0 holds out
   different games. Across 20 seeds the held-out log-loss of the same coefficients has
   a standard deviation of 0.0025 (old corpus) and 0.0022 (new). The new seed-0 value
   is the lowest of the 20. ±0.0005 is about 0.2 standard deviations of that noise, so
   no absolute check at that width could pass across two corpora.

Every conclusion above holds on the new corpus. Served at decision time, the shipped
curve fails the 3pp bar (4.31pp). The refit passes it (1.87pp) and passes every
ADR 018 regional bar, `winning_scramble` narrowly at +4.87pp against 5pp. The refit's
edge over the shipped coefficients is about 0.0023 on both corpora.

The lesson for every later number: a paired comparison on the same held-out games
cancels split noise, and Plan 001's G1 to G7 are paired. An absolute held-out
log-loss, such as the README's or an off-corpus month's, carries about ±0.005 of split
noise at 95% and is reported with its spread across seeds.

## Decision

1. **Refit on decision-time evals.** Each row's eval is the eval of the position the
   row describes, from that side to move's point of view: the previous comment's eval.
   The initial position has no prior eval and is not a row. Clocks stay at their
   pre-move values.
2. **Version the dataset.** `extract_dataset.py` writes `schema_version = 2` on every
   row. Files without the column are version 1, the misaligned layout.
   `data/positions.parquet` is version 1.
3. **Do the refit through Plan 001 (curve v3)**, whose gates
   were fixed before any measurement on the new corpus. If v3's added features fail,
   the aligned fourteen-feature refit ships on its own, because it is the defect fix.
4. **Stop citing 0.575** as the held-out accuracy once this ADR is accepted. The
   honest aligned baseline is about 0.580 on the old corpus; the v3 corpus replaces it.

The extractor fix is in `research/swindlefish/data/extract.py`, test-first. The old
POV test asserted the misaligned pairing and was changed on purpose, with a comment.

## Alternatives considered

- **Keep the shipped coefficients and shift the app's evals by one ply.** Rejected.
  The app would then need the eval after a move that has not been played, which is
  the look-ahead the defect smuggled in. It is unavailable at decision time.
- **Subtract a fixed +3.8pp in the app.** Rejected. The offset is an average; a level
  shift does not fix a slope learned on the wrong input, and the worst-decile error
  would remain unmeasured.
- **Keep 0.575 with a footnote.** Rejected. It measures a model with information the
  product never has.

## Consequences

**The public numbers move.** README's 0.575 benefits from a one-ply look-ahead. The
Lichess formula (0.738) and Stockfish WDL (0.801) rows were scored on the same
misaligned evals, so all three need re-measurement on the v3 corpus. The §7 off-corpus
re-run (1.86pp on 2025-06) used the same extractor, so it validated the alignment the
curve was trained on, not the one it is served with.

**Earlier research numbers are not rescored here.** ADRs 003 to 021 that used
`positions.parquet` or `narrowness_sample.parquet` measured on version 1 rows. Most
compare two models or two groups on the same rows, so both arms carry the
misalignment, but that has not been checked one by one. A result that rests on an
absolute curve reading, such as ADR 018's regional residuals, is re-measured by
Plan 001.

**Makes easy:** training and serving share one definition of a row, enforced by
tests and a version column. The opt-in replay also stores FEN and the played move,
which several candidates in Plan 001 need.

**Watch for:**

- A version 1 file silently loaded by a v3 script. Readers select columns by name, so
  nothing fails; check `schema_version` before fitting.
- `narrowness_sample.py` now samples with the new alignment. Regenerating
  `narrowness_sample.parquet` will not reproduce ADR 020's SHA-256
  `7b6f6cf0…`; reproduce ADR 020 from its own commit.

## The methodological finding

Every check this project ran compared the curve with the data it was fitted on, in the
same layout. Held-out splits, regional residuals, and the off-corpus month all read
rows produced by the same extractor, so all of them inherited its misalignment and
passed. None compared a training row with what the app computes for the same position.

The defect surfaced only when a row was checked against an independent engine search of
its FEN. Future datasets get the same test: sample rows, search their FENs, and
compare the stored eval with the fresh one. A disagreement in sign or size at that
step is a training/serving mismatch, whatever the held-out metrics say.
