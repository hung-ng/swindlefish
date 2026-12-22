# Does extra search help on uncertain positions?

Keep uniform search at this budget. The adaptive rule identified positions where the first pass struggled. On the 1,022 boards it picked, extra search cut average error from 2.11 points under uniform search to 1.59. On the other 3,062 boards, error rose from 1.42 to 1.71. That smaller average loss affected three times as many boards and outweighed the gain.

## Results

The table gives each game equal weight. The reference was a fresh classical search with 480,000 nodes per board and a median completed depth of 17. Lower errors and disagreement rates are better. [Full results](next-adaptive-results.json) include paired intervals and search counts.

| Policy | Million nodes | Summed seconds | Score error | Top move differs | Move cost error | Five-point call differs |
|---|---:|---:|---:|---:|---:|---:|
| First pass only | 81.52 | 67.40 | 1.939 | 36.52% | 1.751 | 9.33% |
| Uniform | 162.81 | 134.98 | 1.594 | 31.49% | 1.540 | 7.86% |
| Adaptive | 163.40 | 136.88 | 1.680 | 33.79% | 1.628 | 9.13% |
| Random second pass | 163.34 | 134.42 | 1.762 | 34.23% | 1.736 | 9.42% |
| Fixed depth 12 | 248.13 | 215.41 | 1.449 | 24.78% | 1.484 | 6.49% |

Adaptive search raised mean absolute score error by 0.086 points versus uniform search, with a paired 95% interval of +0.045 to +0.127. It reduced error by 0.082 versus random selection, with an interval of 0.042 to 0.122 in its favor. Of the deeper search's 349 five-point calls, adaptive search missed 75 and made 112 extra. Uniform search missed 66 and added 95.

The three equal-budget policies targeted 163.36 million nodes each. Adaptive search actually spent 0.36% more than uniform. After seeing early stops, we checked the 497 games where all three policies spent within 0.1% of the game target. Adaptive search still raised error by 0.089 points versus uniform, with a 95% interval of +0.046 to +0.131.

Depth 12 gave the closest scores and took 60% longer than uniform search. Median search time per sampled game was 255 ms for uniform, 260 ms for adaptive and 354 ms for depth 12. Times sum native searches and selection time under shared load with two workers. They exclude engine startup, sampling and judging. Each second-pass policy pays for all 4,084 probes and 1,022 new searches.

We switched the judge to NNUE at depth 15 for 1,024 boards in 128 games. Adaptive search averaged 5.713 points of error versus 5.665 for uniform. The difference of +0.048 points had a 95% interval of −0.027 to +0.123. The check leaves room for a small advantage either way.

## Can the second pass reuse the first?

After seeing the main result, we [repeated the comparison](next-adaptive-warm.json) on those 128 games. We split each game into two blocks of four boards. One Stockfish process kept the most uncertain board so far while the other probed the next. That required two 16 MB hash tables and left only one process searching at a time.

We searched the selected board again with its hash table and move ordering heuristics intact. Stockfish still started a new search. The matching cold control cleared both before searching the same board. Each policy paid for 1,024 probes and 256 second searches. Both spent 40.98 million nodes against a target of 40.96 million. Uniform search used 40.73 million. Summed search times were 28.79 seconds warm, 29.50 cold and 36.51 uniform. The schedule and host load differed from the main run.

Keeping state cut score error from 1.716 to 1.668 against the classical reference, a paired change of −0.048 points with a 95% interval of −0.092 to −0.004. Uniform search averaged 1.629. The warm policy's difference versus uniform was +0.039 points with an interval of −0.036 to +0.114. Against NNUE it was +0.013 with an interval of −0.066 to +0.092. Neither comparison establishes a gain over uniform search.

## Pilot design

We gave each policy 40,000 nodes per board to spend across one game's sample. Uniform search split the balance equally among the boards left. The adaptive policy probed every board for 20,000 nodes, then ranked boards by the range of their last three completed engine scores. It spent the balance on the highest quarter, rounding up. A random control used a hash of the game and board index to pick the same number. Both policies skipped boards where Stockfish had already stopped short of its probe limit.

The pilot uses native classical Stockfish 16 with one thread, one line and a fresh 16 MB hash table for every search. A second search starts over. We charged both policies for all probes, including those they replaced. After each search, we deducted the actual node count from the balance. Stockfish checks limits periodically, so the last search can overshoot. Some forced mates finish early. We ignored the score from a node-interrupted iteration and counted its nodes and elapsed time.

The main comparison measures mean absolute score error against a separate 480,000-node search on every board. We use the project's [engine points scale](../research/swindlefish/winprob/mistake.py), a logistic transform with slope 0.00368208 after clipping to ±1,000 centipawns. We report points on a 0 to 100 scale. For each played move we reverse the successor's perspective, subtract its score from the original score and check whether the drop exceeds five points. We also compare top moves and run classical depth 12 without a node cap.

We average errors within each game, then give each game equal weight. Paired 95% intervals use 1.96 times the standard error of game differences. They assume independent games even when players or opening positions recur. The reference shares the evaluator and can repeat much of a shorter search. We also check a quarter of the games against a fresh Stockfish 16 NNUE search at depth 15.

We took eligible indices 816 through 879 from each of eight November 2026 Lichess windows. We checked the 512 games against earlier v5, v6.1, browser, depth, clock and grading samples. A hash chose the reviewed side and up to four of its decisions per game. We skipped the initial board, forced decisions and moves without a played reply. Each pair contains the positions immediately before and after the move. Two short games supplied one pair each. The other 510 supplied four, for 2,042 moves and 4,084 boards.

This tests search stability for post-game analysis. The five-point rule is the project's engine label. The trial grades use a human forecast with game history and up to 20 lines. These scores cannot establish grade accuracy, human outcomes or full browser review times. The pilot leaves the frozen trial and December games untouched.

## Reproduce the pilot

Start at the repository root with the [November data](v61-reproduction.md), the [earlier study rosters](v62-reproduction.md) and the [Stockfish 16 binary and network](depth11-reproduction.md). The search commands use up to two single-threaded processes. Run them in order. Keep the individual results under `data/next/adaptive/` local.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
python research/scripts/followups/next_adaptive.py
python research/scripts/followups/next_adaptive_nnue.py
python research/scripts/followups/next_adaptive_score.py
python research/scripts/followups/next_adaptive_warm.py
python -m pytest research/tests/test_next_adaptive.py -ra
ruff check research/scripts/followups/next_adaptive*.py research/tests/test_next_adaptive.py
```
