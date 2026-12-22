# Does the opening change the practical score?

Keep v6.1's clock response and move grades as they are. A small correction
for the opening improved predictions in two November samples. The best
version to investigate next caps the change at two points. Its main
weakness is the jump when the correction first takes effect.

This study uses the [Lichess rated archives](https://database.lichess.org/).
It leaves the public default and the [December check](grading-december.md)
unchanged. See the [protocol](opening-protocol.md) for the order of the
experiments and the [aggregate results](opening-results.json) for the
estimates, intervals and checks.

The [follow-up study](opening-continuity.md) tests an earlier start and
a gradual return to v6.1 on two further samples.

## What happens after 1.e4 e5 2.Nf3?

White is rated 1812, Black 1789. Both clocks start at three minutes
with no increment. The score is White's expected points out of 100,
with a draw worth 50.

| Clocks after 1...e5 | Time for Nf3 | v6.1 | Capped correction | Move grade |
|---|---:|---:|---:|---|
| 3:00 and 3:00 | 2 s | 54.43 | 53.94 | Good |
| 3:00 and 3:00 | 8 s | 50.49 | 50.00 | Good |
| 2:58 and 2:57 | 2 s | 55.24 | 54.76 | Good |
| 2:58 and 2:57 | 8 s | 51.76 | 51.27 | Good |

The first pair uses the usual Lichess opening clocks. The second uses
the clocks from the [UI example](../app/src/RenderedFixtureApp.tsx).
That example used synthetic scores.
Both replays give Nf3 a cost below 0.004 points. The board forecast
uses the new clocks and recent pace. Grading holds the clocks and
history fixed to isolate the move.

The second sample included 9,459 games with this opening. White took
six to ten seconds on Nf3 in only 98 of them. The loss interval for that
subset spans both improvement and harm. The data give little reason
to make an exception for Nf3.

## Opening calibration

We used 16 October windows to count moves and earlier appearances, then
fit corrections on 761,229 positions in 32 other October windows. We
scored both colors after half-moves 3 through 6 in 3+0 games, using the
app's v6.1 code and classical Stockfish 16 at depth 12. The main
comparison covers 845 lines, including the prefixes needed to reach
less common moves. A line is an exact move sequence. Two paths to the
same board can have different corrections.

The first November sample had 255,718 supported positions in 98,101
games. After inspecting it, we specified a gentler correction and a new
clock smoother, then tested them on 185,773 positions in 71,400 other
November games. Each sample covers 57% of eligible positions. In the
second, coverage fell from 88% on half-move 3 to 29% on half-move 6.
The estimates below apply only where the opening list has a match.

Lower log loss is better. Each cell gives the change from v6.1 and
an approximate 95% interval. The unit is one millionth of log loss.

| Correction | First sample | Second sample |
|---|---:|---:|
| Half-move and search width alone | −535 [−727, −343] | −147 [−371, 77] |
| Each line and width fitted separately | −71 [−461, 319] | +438 [−169, 1045] |
| Pull smaller estimates toward the half-move average | −815 [−1114, −517] | −338 [−763, 88] |
| Share the line adjustment across search widths | −854 [−1155, −553] | −503 [−858, −149] |
| Reduce that adjustment near the edges and cap it | | −509 [−693, −324] |

The capped version reduced log loss from 0.679288 to 0.678779. It
improved 14 of 16 windows. The gain persisted with equal weight per
game and when neither player appeared in the October sample. The
2,331 positions in the less common lines alone were inconclusive,
as were the 2,827 positions included only to reach a longer line.
Tests on four other time controls were exploratory. The 3+2 interval
included zero.

As a follow-up, we applied the same cap and taper with only half-move
and search width. Adding the opening line improved loss by 306
millionths, with an interval of 177 to 434, in favor of using the line.
The capped and uncapped versions were too close to rank by loss.

### Where the live score jumps

| Absolute change above five points | v6.1 | Shared adjustment | Capped adjustment |
|---|---:|---:|---:|
| White's second move, 71,400 games | 776 | 4,144 | 1,264 |
| Black's second move, 53,999 games | 977 | 703 | 483 |
| White's third move, 36,832 games | 1,051 | 547 | 767 |
| Black's third move, 23,542 games | 1,786 | 573 | 1,101 |
| First departure from the list, 1,074 sampled games | 37 | 79 | 29 |

The capped version added 608 crossings on entry and removed 120.
After 1.e4 e6 2.Bc4 alone it added 101 in 251 games. These counts
describe live swings in either direction. They do not count blunders.
Changing the clock to zero or twelve seconds spent preserved the app's
cost and grade on all 1,042 sampled 3+0 turns.

The exit check sampled one game in 64 and included early departures.
It overlaps the main sample. We excluded one departure with a clock
increase in a game without increment. A useful next test would fit
the first two half-moves too and measure whether entry swings move
earlier in the game.

## Familiarity and hesitation

We counted earlier appearances of each player in that color and exact
line using the reference windows across five time controls. The counts
use move sequences even if the first clocks differ from the base. The
forecasts require standard first clocks. A player with no recorded
appearances may have played the opening outside the sample.

After accounting for general activity, adding prior appearances improved
loss by 35 millionths in the first sample. The second estimate was 11
millionths with an interval ranging from 11 worse to 32 better. Neither
sample established that the effect of time spent depends on opening
popularity or a player's prior appearances. The capped correction
requires no player history.

The report also breaks out each step of the fit for the four other
time controls. For example, adding pace to the pooled forecast hurt
accuracy in 10+0 in both samples. Adding prior appearances to general
activity gave no clear improvement in both samples for any control.

## Smoothing the clock

We varied the last move from zero to twelve seconds on 11,552 positions
in the second sample. We recomputed all clock and pace inputs together.
Accuracy below uses actual times across all 185,773 turns.

| Method | One-second increases | 99th percentile absolute step | Change in loss, millionths |
|---|---:|---:|---:|
| v6.1 | 12,476 | 1.83 points | 0 |
| Average three neighboring readings | 7,160 | 1.15 | +11 |
| Interpolate every three seconds | 0 | 1.04 | +50 |
| Weighted decreasing fit | 0 | 1.15 | +14 |

The weighted fit with the capped correction also trailed the cap alone
by 12 millionths. Its interval just includes zero. All methods keep
the original step from twelve to thirteen seconds. Smoother curves
also cost more model evaluations. We did not measure browser latency.

## Reproduction

Use the repository root and the [Stockfish 16 executable](v5-reproduction.md)
at `data/v5/Stockfish-sf_16/src/stockfish`. This study uses classical
evaluation. It needs neither Maia nor the earlier fitting reports.
The archive reads total about 1.8 GB. Use a fresh `data/openings/`
directory if the engine, inputs or settings change.

For an independent run, start in a clean checkout and set
`export SWINDLEFISH_OPENING_REPLICATION=1` before running any commands.
Keep it set through the later studies. The scripts will write reports
under `data/openings/` and record the checksum of your local selection
before validation. This lets you use a different build of Stockfish 16
without changing the published reports. The default commands below
write reports under `docs/`.

```sh
uv sync --frozen --extra dev
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=3
(cd app && npm ci)
python research/scripts/openings/opening_sample.py october
python research/scripts/openings/opening_sample.py november
python research/scripts/openings/opening_sample.py confirm
python research/scripts/openings/opening_search.py
python research/scripts/openings/opening_replay.py october
python research/scripts/openings/opening_fit.py
python research/scripts/openings/opening_replay.py november
python research/scripts/openings/opening_replay.py confirm
python research/scripts/openings/opening_score.py
python -m pytest research/tests/test_openings.py
node --test app/bench/openingClock.test.mjs
```

The scripts keep games, hashed identities, engine searches, fitted
parameters and full diagnostics under `data/openings/`. They check
game overlap across windows, including any earlier November clock
sample under `data/opening-clock/windows/`. The forecast process
receives moves, clocks, ratings and sampling flags. The scorer joins
the outcome afterward.

In the report, `p` is v6.1 and `taper` is the capped adjustment.
`loss` gives the mean paired difference, lower bound and upper bound.
`by_game` weights every game equally. The intervals use the largest
standard error across game, archive window and player clustering.
The player estimate accounts for shared players in either color and
repeat pairings. These are approximate intervals for individual
comparisons. Both samples come from the same month, and the many
subgroup checks increase the chance of a false positive.
