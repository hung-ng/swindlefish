# Full-game test of the opening correction

Use the [earlier bounded update and gradual return](opening-continuity.md)
unchanged. The SHA-256 of the local selection file is
`b6db3f5dc1d6e41a11f342b099479015132625edbf9351ca99ac42d50fb9e435`.
Use the same classical Stockfish 16 searches, v6.1 weights and opening
list. Do not read the December sample. Keep the app and grades unchanged.

## Sample and stopping rule

Take one complete frame in each of 32 windows of the November 2026
Lichess rated archive at phase 0.78. Use human 3+0 games with standard
starting positions and first clocks, integer ratings, at least three
half-moves and complete clocks that never increase. Include normal results
and time forfeits. Reject overlap with earlier opening samples and check
the separate complete-game diagnostic by site. Use the second hex digit
of the site hash to assign the reviewed color as before.

Retain every eligible opening. Follow a simple one-in-eight sample
throughout the game, selected when the fourth hex digit of the site hash
is 0 or 1. Do not change the sample after inspecting scores. The previous
sample had 1,297 selected games and a standard deviation of 0.034 for
the change in summed loss after leaving the list. About 10,000 games
would give a nominal 95% half-width near 0.0007 before clustering.

Check every selected game through its last move for legality. Evaluate
live states after the first half-move and before the final played move.
There is no horizon cutoff. When the list ends, keep applying the same
update limit toward v6.1. Once the difference vanishes, all later loss
differences in that game are zero. Include those turns in the denominators.
Verify this shortcut with complete app replays using fresh searches on
the lowest selected hash in every fourth window starting with window 0.

## Measurements

Use paired natural log loss with a draw worth half. Negative changes
favor the correction. The primary measure is the same sum per eligible
game as in the previous test. Sum all opening differences and add eight
times the sampled differences after departure. Divide by the total
eligible games, including games with no match. Report the two parts
separately. Estimate uncertainty using the largest standard error from
clustering by game, archive window or shared players in either color,
with repeat pairs counted once.

Also report the direct unweighted result on just the complete sample,
the difference per live position, the average of within-game mean
differences, Brier score, duration after departure and coverage. Check
outliers, window consistency, review colors, rating groups, game length
and time forfeits as diagnostics. Treat those checks as exploratory.
Require an upper 95% bound below zero on the primary measure, an
improvement in the direct complete-game sum, no amplified or reversed
updates and no new crossings above five points to advance to a separate
release evaluation. Assess a benefit after departure only if its own
interval excludes zero. No result from this study promotes the model.
