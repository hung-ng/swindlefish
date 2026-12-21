# Testing NNUE at depth 11

Use the next 32 eligible games in each of the eight November replay
windows, after the 500 games used in v6.1 and the 16 used for the
previous browser trial. Keep the same hash rule for the reviewed side.
Exclude the old samples and the clock study. Leave December alone.

Compare independent, single-threaded Stockfish 16 searches with a
16 MB hash table reset before each position. Use classical depth 12,
NNUE depth 12 and NNUE depth 11. Search up to 20 lines for the
reviewed player and one for the opponent and final board. Preserve
the complete history of evaluations for each run. Check native
searches against the existing browser references before interpreting
the comparison. The two earlier timing studies measure browser costs.
Report native throughput separately.

The primary result is the paired change in expected-points log loss
from NNUE 12 to NNUE 11 with the frozen v6 forecast, giving each
game equal weight. Compare both to the classical v6.1 trial. Also
apply both frozen curves to each set of evaluations. Report per-turn
results, game-clustered 95% intervals, calibration and changes in
move assessments, including narrow wins. Exclude the starting board
and the unplayed final state from expected-points scoring.

Check the private trial with full Maia and the Lichess clock option.
Measure how changes in search depth affect the candidate list, human
move predictions and mistake risk. Treat these and all subgroup
comparisons as exploratory. Do not tune on this panel or change
published defaults. An interval crossing zero does not establish
that the two depths are equivalent.
