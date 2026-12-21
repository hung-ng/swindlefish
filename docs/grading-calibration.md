# Choosing a calibration adjustment

Keep the published app and frozen v6.1 weights unchanged during
testing. Fit three adjustments to the classical depth-12 positions
from September. V6.1 already used these for depth adaptation.
Compare on the matched October depth-12 sample. Both earlier sets
used one search line. The 2,000 November reviews use the actual
mix of search widths. Read their scores only after choosing the
adjustment.

Use regularized logistic regression with penalty 100 toward the
identity, no intercept for side-to-move bias beyond one constant
and a positive slope for each segment. Try one slope, separate
slopes within and beyond 1.5 absolute log odds, and the segmented
fit with rating gap, mean rating, phase, legal move count, check
and time pressure. Keep clock and rating advantage terms
nonnegative. Preserve material bounds. Weight games equally.

Choose the smallest October game loss among options with no worse
turn calibration gap than unadjusted v6.1, including no change.
Check every option in November as a diagnostic. An adjustment can
replace v6.1 as the December candidate only if it was selected in
October, the upper limit of its paired 95% interval for November
game loss change is below zero, and its worst turn calibration gap
does not increase. Otherwise keep the frozen v6.1 candidate.

Report rating bands below 1400, 1400 to 1799 and 1800 or above,
and clock bands under 3, 3 to under 10, 10 to under 60 and 60
seconds or above. Split turns at moves 10 and 30. For reviewed
positions with at least two legal moves, use the difference between
Stockfish's first and second choices on the project's engine points
scale. Split at five and fifteen percentage points. This measures
the cost of missing the best option. Also report check, forced
replies and the two search widths. Treat these as diagnostics.
No adjustment will fit to the study games.
