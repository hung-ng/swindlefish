# Why short games lost accuracy

The [complete-game study](opening-games.md) found higher loss on games
with fewer than 40 live positions when each game received equal weight.
In that sample White scored more often in short games and the correction
usually lowered White's forecast. The loss changed sign with the color
of the final mover. Early positions and normal endings contributed most.
These observations motivate the checks below.

## New games

Read two complete frames from each of 32 November 2026 Lichess windows
at phase 0.18. Use the [same eligibility rules](opening-games-protocol.md),
selection checksum, Stockfish settings, review colors and live positions.
Check for overlap with previous opening samples and the November grading
roster. Do not refit or change the model. Keep December separate.

Retain every eligible opening and the complete moves of every short game.
Verify legal play and checkmate on the board. Follow the gradual return
until convergence or the last live position in all games with 2 to 15
live positions and in one in eight with 16 to 39. Select the latter by
the fourth site hash digit, 0 or 1. Multiply their post-opening changes
by eight. Also score the unweighted one-in-eight sample across both
groups. Use games with at least 40 live positions as opening controls
only. A game of 41 played half-moves has 40 live positions. Audit the
lowest selected hash in every fourth window with full app reviews.

## Checks

The main test is whether the increase in mean within-game log loss
repeats below 40 live positions. Compare with the sum per game and with
squared error. Use the earlier paired intervals clustered by game,
archive window and shared players. Include unmatched games and zero
tails. Report the opening and the return separately.

Check whether the shortest games contribute disproportionately. Compare
2 to 15 and 16 to 39 positions. Split by checkmate, time forfeit and
other endings, and inspect games around the cutoff. Track White's actual
score and the direction of the correction. Contrast the usual update
with the same update omitting line effects. Check for changes in the
outcome mix within comparable openings, ratings and clock readings.
Inspect sensitivity to review side, players, windows and individual lines.

All explanations and subgroups are diagnostic. A future result, ending
or game length is never an input to a forecast. This study cannot
authorize a release.

## Additional diagnostic before scoring

In the earlier one-in-eight sample, early checkmates accounted for
much of the short-game loss. Check queen mates on f7 and f2 and report
the result with and without them. Separately, look for signals available
at prediction time across games of all lengths. Compare White's second
move Bc4, Qh5 or Qf3 with other second moves. On White's third move,
check whether the bishop and queen both attack f7. Group by the moves
and board visible at that moment only. Include successful defenses.
These are exploratory comparisons.
