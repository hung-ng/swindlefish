# Human move study plan

Recorded after drawing the samples and starting inference, before
scoring the moves. This is exploratory. Other studies have already
used these months. No release decision depends on this comparison.

Fit the clock correction on one decision per September 2026 Lichess
game, 3,000 per window. Check October's existing 3,200 single decisions
and report November separately. Use the 2,000 [grading games](grading-protocol.md).
For the reviewed side, take the 12 lowest hashes of game ID and
zero-based ply after ply zero, or all such turns in a shorter game.
Drop forced decisions. Never include the unplayed final board.

The main comparisons on November are Maia-3 5M with eight boards
against nearest-band Maia for first-choice accuracy, and the correction
with both clocks against the same architecture with no time inputs
for move log loss. Use all legal moves. Average within games first and
give each represented game equal weight. Use paired differences between
game means and 1.96 standard errors for 95% intervals.

Show top-three matches, Stockfish's coverage and the cost of restricting
each policy to its candidates. Include both Maia-2 checkpoints, Maia-3
with only the current board and corrections with time control alone
and with the mover's clock. Examine short clocks, ratings, game stage
and boards absent from the fitting sample. Keep the training setup
fixed for all four corrections, with five epochs, three seeds and a
16-unit hidden layer. Do not select a model on November.
