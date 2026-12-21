# Opening tactics test plan

Keep the [earlier bounded opening correction](opening-games.md) and its
selection checksum as the comparator. Use v6.1, classical Stockfish 16,
depth 12, and the same review widths. No application changes, December
games or retuning on the new sample.

## Predictions

Use the earlier November opening, confirmation, holdout and return
windows for frequencies of human replies. For each supported prefix
through half-move six enumerate legal defenses and which allow mate in
one. Also check positions where the twentieth Stockfish reply is at
least 100 centipawns below the best, or every legal move was searched.
Here we can classify replies outside the top twenty as costly. Only
include positions where a costly reply is possible for that test.

Estimate the two risks by prefix and defender rating, shrinking toward
the prefix rate. Test reply log loss against prefix alone and against
the pooled rate among eligible positions. Use only information through
the current board for predictors. The actual next move supplies a label.

Fit residual logit adjustments on the earlier complete-game and
short-game windows of November, including all game lengths. Use the
same two-point cap, step limits and return to v6.1 as before.

- Tactical risk uses the two predicted error rates and whether the
  board allows each error.
- Adaptive calibration lets the shift vary with rating, position,
  time spent and the difficulty of finding a defense. Include a
  separate fit that weights each turn by inverse game length during
  training only.
- Fit the tactical and adaptive features together as well.
- At a legal mate in one, test returning to v6.1 immediately, both
  alone and with the combined fit. Keep scoring until the forecasts
  coincide or the game ends. Count amplified and reversed updates,
  new swings over five points and the size of the largest amplification.

## Test sample

Use two frames in each of 32 new November 2026 windows at phase 0.51.
Use the [same eligibility and live positions](opening-games-protocol.md).
Check for duplicate games and overlap with earlier opening and grading
samples. Score every eligible opening. Follow all games with fewer than
16 live positions and all that allow mate in one on the first departure.
For other games follow one in 32, using the fourth and fifth site hash
digits 00 through 07. Weight the latter continuations by 32. Also report
the unweighted hash sample alone across all strata. Check eight complete
app replays using the smallest selected hash in every fourth window.

## Decision

The primary comparison is the combined fit with the mate reset against
the earlier opening correction, using summed paired natural log loss
per eligible game. Negative is better. Require an upper 95% bound
below zero, a negative direct estimate, no reversals, amplifications or
new swings over five points, and no increase in mean within-game loss
for games with fewer than 40 live positions to recommend replacing
the research candidate. Use the largest standard error across games,
archive windows and shared players, accounting for repeat opponents.

Report opening and post-opening contributions, mean within-game loss,
squared error and effects in very short games. Check rating groups,
review side, threats, queen mates and comparisons to unadjusted v6.1.
Short-game queen mates can be identified from the recorded final move.
All secondary comparisons are exploratory. No result ships a model.
