# December check for the classical grading model

Choose one candidate by the [October and November rule](grading-calibration.md).
Freeze the adjustment, model weights, replay code and engine before reading
any December game. A failed check leaves the published v2 default in place.
Passing permits a release review of the grading model alone. It says
nothing about the accuracy of the timeout or mistake-risk forecasts.

Use the December 2026 Lichess standard rated archive. Read one complete
frame at each of eight byte offsets, with phase 0.19837 as in November.
Use the same eligibility, hash order, side selection, index 548 and 250
games per window as the [November protocol](grading-protocol.md).
No substitutions. Check the month and uniqueness of all 2,000 games.
The older v5 and v6 checks use another phase and a different search.
Do not pool results or use those checks to select the grading candidate.

Run one classical Stockfish 16 thread per worker, 16 MB hash, depth 12,
a fresh search per distinct FEN and width. Request 20 lines for the
reviewed side, one for the other side and the last board. Use the same
app replay and exclusions as November. Score the actual played turns
after the first. Apply the selected fixed adjustment only to the
expected score conditional on a played turn.

Require all four conditions.

1. The upper end of the paired 95% interval for game-weighted log loss
   versus v2 is below zero. Average the per-turn loss changes within
   each game and treat games as independent clusters.
2. The largest absolute calibration error across ten quantile groups
   of turns is at most three percentage points.
3. On turns with at least ten points of disagreement with the Lichess
   formula, the candidate has strictly lower turn log loss.
4. Repeat the third check against the project's historical Stockfish
   WDL proxy with material fixed at 58. Empty comparison sets fail.
   Report both bootstrap intervals and the subgroup diagnostics.

Also report the Stockfish 16 formula using the observed ply and the
engine's displayed centipawns. The proxy predates this check, and
the two formulas can disagree sharply. Keep the Stockfish 16 result
separate from the four decision criteria.

The runner records a decision locally. It cannot change the default,
publish weights, refit a model or replace a completed December result.
