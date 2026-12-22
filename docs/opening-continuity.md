# Can the opening correction avoid artificial swings?

**Keep v6.1 unchanged.** The new correction improved forecasts while
games followed the opening list. A gradual return to v6.1 kept the
score changes consistent when games left the list. Once those later
moves counted, the accuracy gain was too uncertain to meet the criterion
for advancing the model. The [next study](opening-games.md) follows
10,309 more games through their last live positions.

The [first study](openings.md) improved v6.1's forecasts by adjusting
the score for the opening. Starting the correction on White's second move
sometimes made a small change look like a large one. Starting on move
one helped but still introduced 280 new swings over five points in the
second development sample.

## How the update works

Keep the app's pregame score. After a move, take the change in v6.1's
live forecast from the same player's perspective on both boards. Keep
its direction and at least half its size. Within those limits, choose
the score closest to the opening estimate. For example, if
v6.1 drops from 55 to 51, the adjusted forecast can fall by two to four
points from its own previous reading. A flat reading stays flat.

The estimate uses the October fit, with a separate adjustment for each
of 924 prefixes across the first six half-moves. The first two use half
the fitted shift in log odds. Half-moves 3 to 6 reuse the earlier taper.
The final score stays within two points of v6.1. The forecast uses only
moves already played. Grading still uses the original fixed-clock model.

We compared five ways to start or limit the correction in the two earlier
November samples. Only the two that limited all adjusted updates passed
the [selection rule](opening-protocol.md#independent-check-of-jumps-at-the-start-of-the-game).
Starting on White's first move had lower loss. We saved that choice
before collecting the independent sample.

## Independent opening test

The [results](opening-continuity.json) cover 687,710 of 978,978 eligible
positions in 3+0 games. At least one position matched in 161,956 games.
The selected method reduced loss in all 32 archive windows. Lower log
loss means more accurate predictions. A draw counts as half a win.

| Forecast | Mean log loss | Swings over five points | Newly over five |
|---|---:|---:|---:|
| v6.1 | 0.679155 | 10,257 | 0 |
| Earlier capped correction | 0.678824 | 8,371 | 1,572 |
| Earlier start with limited updates | 0.678705 | 6,292 | 0 |

The new correction reduced loss by 0.000450 per supported turn. The
approximate 95% interval for the reduction was 0.000375 to 0.000524.
It also improved the Brier score, the game-weighted result, both
review colors and the 7,431 games with neither player in the October
sample. Dropping the line adjustments while retaining the half-move,
search width and update rule gave up 0.000145 of the gain.

On half-moves 3 to 6 alone, the new method beat v6.1 by 0.000557 but
trailed the earlier correction by 0.000054. The overall gain over that
correction comes from including the first move by each side. The sample
of 19,053 games reaching 1.e4 e5 2.Nf3 was inconclusive on its own.

The limit prevents a larger or reversed change while active. That is a
property of the rule. The accuracy test checks what it costs to enforce
it. On the 10,257 turns where v6.1 moved by more than five points,
the new correction reduced loss by 0.001468. These live changes count
both directions and have no effect on blunder labels.

## What happens when the game leaves the list?

The [primary protocol](opening-protocol.md) returns to v6.1 at the first
unsupported move. Even if every adjusted move preserves the direction of
the original update, switching off a two-point adjustment can still
change the next update by two points.

After inspecting the scores within the list and before scoring exits,
we added one diagnostic. Set the target to v6.1 on every subsequent live
move and keep the same limit on the update until the difference vanishes.
This can only reduce the remaining difference or leave it unchanged.
Terminal results and move grades stay untouched.

An immediate return to v6.1 created 23 new swings over five points
across 2,421 departures, even though the total count fell from 84 to 82.
It also reversed the direction of 329 updates. The gradual return
produced 59 swings with no new crossings or reversals.

For the [complete-game check](opening-return.json), we replayed the
recorded classical searches from the [November grading study](grading.md).
All 379 eligible 3+0 games had standard initial clocks and distinct
sites from the earlier opening samples. The adjustment persisted for a
median of one more half-move and at most ten. The loss difference across
26,295 live positions was inconclusive. This diagnostic used existing
games, so we ran one more independent test.

## Final independent test

We fixed the gradual return without further fitting and took 32 fresh
November windows of one frame at phase 0.43. We required a 95% upper
bound below zero for the overall loss change, no new five-point crossings
and no amplified or reversed updates.

The [final sample](opening-followup.json) contained 82,463 eligible
games. We observed up to 24 half-moves, stopping before the last played
move. The correction reduced loss by 0.000450 per supported turn across
347,619 turns in 81,778 games. For the more expensive searches after
departure we sampled one game in 64 using the same site hash rule. Of
1,297 selected games, 1,284 had a valid departure to check.

| First departure | Swings over five points | Newly over five | Reversed |
|---|---:|---:|---:|
| v6.1 | 40 | 0 | 0 |
| Immediate return | 34 | 12 | 159 |
| Gradual return | 22 | 0 | 0 |

We followed each departure until the difference vanished or the live
history ended. Across 3,324 updates the gradual return never increased
or reversed a change. The correction lasted at most 12 more half-moves.
Nine games ended with a difference still present on their last live
board. None reached the observation limit with an outstanding correction.

Once the difference vanishes, later positions contribute zero to the
comparison. To estimate the total change in log loss per eligible game,
we summed all supported differences, weighted sampled differences after
departure by 64 and included zeroes for games without a match.

| Change in summed loss per game | Estimate | Approximate 95% interval |
|---|---:|---:|
| Inside the opening list | −0.001897 | −0.002368 to −0.001426 |
| After leaving the list | +0.000638 | −0.001281 to +0.002556 |
| Combined | −0.001259 | −0.003267 to +0.000748 |

The combined interval includes zero. The smaller sample after departure
accounts for most of the uncertainty. A study with more complete exits
would be more informative than another comparison of opening lines.
All windows come from the same month. The intervals use the
[clustering method from the first study](openings.md#reproduction).
The complete-game diagnostic clusters only by game.

## Reproduction

Run the [first study](openings.md#reproduction) through the October fit
with the same environment and Stockfish 16 executable. Download its two
November samples as well. Then run these commands from the repository root.
The new archive reads total about 800 MB.

```sh
python research/scripts/openings/opening_continuity.py develop
python research/scripts/openings/opening_sample.py holdout
python research/scripts/openings/opening_continuity.py validate
python research/scripts/openings/opening_sample.py return
python research/scripts/openings/opening_followup.py
python -m pytest research/tests/test_openings.py
node --test app/bench/openingClock.test.mjs
```

The first command saves the selected method and October parameters to
`data/openings/trajectories/candidate.json`. The validation commands
check the inputs and reject repeated games. The report fields `p`,
`taper` and `early_bounded` refer to v6.1, the earlier capped method
and the selected method. The field `overall` omits line effects.

To reproduce the optional complete-game diagnostic, first prepare the
[November search records](grading.md#reproduction) through
`grading_search.py`. Run `python research/scripts/openings/opening_return.py`
after the primary validation. It reads November searches only. All raw
games, identifiers, per-game forecasts and fitted parameters stay in
the ignored data directory.
