# Checking the classical grading model

Recorded before scoring the 2,000 additional November games. Use
classical Stockfish 16 at depth 12 with a fresh 16 MB hash table
and one thread per search. Search up to 20 lines before a reviewed
move and one line for the opponent and final board. Use the same
side selection and game eligibility as the full replay study.

Use 250 games per window beginning at zero-based eligible index 548
in the eight November windows. Exclude every previous v5, v6.1,
clock, browser and depth-study game. Require all games. Use the
app's own parsing, model inputs, history and grading. Record the
trial v6.1 expected score alongside v6, v4 and the published v2.
Exclude the initial position and unplayed final board from scoring.
Score outcomes as 1, 0.5 or 0 for the side to move.

Compare v6.1 with v2 by paired log loss, weighting games equally.
Report game-clustered 95% intervals and turn-weighted results.
Check the largest absolute calibration gap in ten quantile groups
of turns against the existing three-point target. Compare against
the Lichess and Stockfish WDL formulas on their respective sets of
turns with at least ten points of disagreement. Also compare v6
and v4. Check ratings, time pressure, move number and position
difficulty. Use only information available before the move for
all predictions. The separate timeout forecast requires unplayed
turns and falls outside this played-turn test.

Fit any new adjustments on earlier months only. Choose them on
October before reading the November scores. Keep frozen v6.1 as
the reference. Record the final choice and thresholds before any
December access. December is an independent check. The November
rehearsal cannot authorize a release.
