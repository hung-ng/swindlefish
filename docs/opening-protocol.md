# Checking early forecasts after a player moves

Keep the public default, the frozen December study and its inputs unchanged.
This experiment concerns the live board forecast in the first three moves. The
app grades moves with the earlier clocks and history fixed. Never use elapsed
time or a future position to change a move grade.

## Sample

Use 48 windows of four frames at phase 0.40937 from the October 2026 Lichess
rated archive. The first 16 windows supply the opening frequencies and prior
player appearances. Fit corrections on the remaining 32 windows. October
outcomes guided the earlier exploratory work. Take 24 new November windows of
two frames at phase 0.69513. Reserve the first two for choosing common seventh
half-moves for a boundary check. Exclude them from every test. Check
disjointness by game, including against the earlier November clock sample
where available. Do not read December data.

Use human games that start normally with ratings, a result, clocks and at
least three half-moves. Keep the first clocks at the stated base and reject
impossible clock increases beyond the increment. The main sample is 3+0. Use
the prior windows to choose the 160 most frequent lines at each of half-moves
3 through 6, plus 32 lower-frequency lines per depth by a fixed hash. Require
at least 12 prior occurrences for the latter. Include the ancestors needed for
replay. At half-move 7 select 80 lines for an exit check. Report coverage and
do not extrapolate to unobserved lines. Use a deterministic subset of other
controls to test transfer.

Use classical Stockfish 16, depth 12, one thread per worker and 16 MB hash,
with 20 lines on the reviewed side and one otherwise. Choose the reviewed side
by game hash. Evaluate each prefix from the side that just moved. A win earns
one point and a draw earns half. Hold results outside the forecast process.

## Comparisons

1. Estimate a correction by opening line, shrinking small samples toward the
   mean at that half-move. Compare with a single correction per half-move, the
   unadjusted app, and the unpooled fit. Check both colors, less common lines,
   new players and new time controls.
2. Compare pace alone with adding move popularity, how often the position
   occurred, and their interactions with time spent. Check whether having seen
   the player play this line before adds information beyond general player
   activity, for both sides. Use only the early October reference sample for
   those features. Missing history is not evidence that an opening is new to a
   player.
3. Smooth the forecast as the last move takes longer. Compare local averaging
   and a monotone curve through spaced clock readings. Rebuild all
   time-dependent features together. Check one-second reversals, largest
   steps, average curvature, and accuracy on played turns. Check both ends of
   the smoothing interval.
4. Evaluate a combined forecast with no personal history requirement. Check
   continuity on adjacent turns from White's perspective, including entry and
   exit. Keep the move grade separate and test the difference between an
   isolated forecast change and a change that would leak into a grade.

Use paired log loss with a draw worth half. Also report Brier scores, forecast
bias and approximate 95% intervals that account for repeated games, players
and windows. Report how consistently the effects appear across windows. Treat
extra splits as exploratory. Evaluate the specified alternatives without
tuning on the November results. A gain here cannot promote a model or replace
the December check.

## Fixed variants and checks

Use the first hex digit of the site hash to sample one game in 16 for
transfer. Use the second digit to assign the reviewed color and the third to
select one game in 16 for a full clock sweep. Fill lower-frequency slots by
hash from lines seen at least 12 times. Include the ancestors as a separate
group. Keep costs and labels from the original app. On sampled turns verify
them against a second replay with a different clock. Measure how often
comparing successive live forecasts instead would cross the five-point mistake
threshold on a move whose actual cost was at most five points.

Fit the log odds of the last mover's expected score with the original forecast
as an offset. Start with a correction by half-move and search width. Compare
separate line estimates, estimates pulled toward this baseline with a
quadratic penalty of 50, and a line residual shared across widths with the
same penalty. Limit fitted log-odds shifts to ±1.5. Apply zero correction
outside supported positions. Try halving the pooled correction as a control on
discontinuity.

Starting from the pooled forecast, compare nested models for pace, popularity,
popularity interacting with pace, general player activity, previous
appearances in that exact line and the interaction of familiarity with pace.
Count both players in their respective colors, using the five controls in the
reference windows. Fit these models on October 3+0 only. Treat the extension
to other controls as a diagnostic.

In the first 12 seconds compare a three-reading weighted average with weights
1, 2, 1 to linear interpolation through readings at 0, 3, 6, 9 and 12 seconds.
Starting at the 12-second value, raise earlier knots where necessary to
prevent a longer wait from increasing the score. Keep the endpoints of the
average and the last knot of the interpolation unchanged. Leave the clock
alone when the interval is infeasible. For the combined test add the pooled
log-odds correction to the interpolated forecast. Compare across all scored
turns and with equal weight for each game. Check the step from 12 to 13
seconds separately.

## Follow-up after checking the first November panel

The first test showed a jump on entry and an accuracy cost for the
three-second interpolation. Use 16 additional two-frame November windows at
phase 0.31751. Keep the same October fit and the same opening list. Recheck
all three questions without using the new window outcomes to select settings.

Compare the shared residual with a tapered version. Use half the shift at
half-moves 3 and 6, three quarters at 4 and 5, and cap the resulting change at
two points. Apply it only inside the opening list. On the clock, try weighted
decreasing isotonic regression on the one-second readings after local
averaging. Use the empirical frequency of each elapsed second at that
half-move in October, plus one, as the weights. Anchor at 12 seconds and leave
later times alone. Compare the clock variant alone and with the tapered
correction. Check the difference from the tapered correction without
smoothing. Keep the assessment of personal history separate from this version,
which needs no player identities.

## Diagnostic after the second panel

The seventh half-move check misses games that leave the list early. Replay the
first move outside the list in a sample of the second panel. Take games where
the fourth and fifth hex digits of the site hash together encode a number
below four. Include every available exit after a supported forecast, up to and
including half-move seven. Use the original forecast on the new position. Keep
this sample out of fitting and measure only the jump at the boundary. Also
count which openings contribute the most new swings on entry and check the
slower Nf3 turns separately.

To isolate the effect of the opening itself, repeat the capped correction
using only the half-move and search width. This comparison is exploratory.

## Independent check of jumps at the start of the game

Use the same 3+0 filter, search list, October training windows and v6.1
forecast. Keep the app's pregame score unchanged. Fit the first two
half-moves like the shared adjustment, using half the fitted log-odds
shift and the two-point cap. Reuse the existing capped correction at
half-moves 3 through 6. Stop at the first missing prefix. Never change a
grade or use a later turn in an earlier forecast.

Compare the earlier start alone with a limit on each live update. From
White's perspective, constrain the corrected change to lie between half
and all of the original signed change. Choose the closest feasible score
to the calibrated target. Compare applying this limit for the first three
or all six half-moves, starting the correction at half-move 1 or 3. Keep
the original capped method as a reference. At the first departure use
v6.1 unchanged, including when the list ends at half-move 6.

Use both earlier November samples for development. Require lower average
log loss than v6.1 on each sample, both overall and on half-moves 3 to 6.
Require zero new absolute swings above five points on all supported moves.
Select the qualifying method with the lowest combined loss per turn. If
none qualify, report the most accurate version limited on all six moves
as a diagnostic only. Save the choice and parameters before scoring fresh
games. Compare the selected method to the same rule without line effects.

Use 32 new two-frame windows of November 2026 at phase 0.10. Check for
overlap against every earlier opening sample. Report paired loss and
intervals as above, equal game weights, Brier scores, bias, coverage, both
review colors, players absent throughout October, and each half-move. For
an accuracy gain require the upper 95% bound below zero versus v6.1 both
overall and on half-moves 3 to 6. Compare directly against the previous
capped method. Count new crossings, changes in direction and mean absolute
changes per half-move. To test the return to v6.1, replay the first exit
in one game in 64 using the previous hash rule, now including departures
at half-moves 2 and 3. Check both total swings and new crossings at exits.
Report any remaining discontinuity. No change to the frozen December study.
