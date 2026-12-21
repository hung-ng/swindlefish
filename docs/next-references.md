# Human forecasts after v6.1

First test how weighting plausible human moves changes the forecast.
The [v6.1 study](v61-experiments.md#does-difficulty-for-both-players-improve-the-forecast)
examined replies only after Stockfish's first choice and charged no time
for that choice. Change the move weights and the clock assumption in
separate tests. The studies below suggest controls for the
[follow-ups](next-protocol.md). None measures a gain over v6.1.

## Which lines to follow

[Probabilistic Chess Eval](https://github.com/alkrol18/probabilistic_chess_eval#validation)
reports mean squared error of 0.1537 with Maia-3 search and 0.1549
with a rating-adjusted Stockfish score alone. Its [test](https://raw.githubusercontent.com/alkrol18/probabilistic_chess_eval/main/scripts/validate_lichess.py)
used one position per game in 200 games and excluded time forfeits.
It didn't isolate the effect of human move weights from extra search.

Use [Maia's probabilities for all legal moves](v62-maia.md#what-the-worker-predicts)
before the app restricts them to searched moves. Keep the same two-ply
tree and leaf scores for the engine line, uniform weights and Maia.
Report how much probability the tree covers through both plies. Try
both options in the [search code](https://raw.githubusercontent.com/alkrol18/probabilistic_chess_eval/main/peb/expectimax.py).
Give omitted moves the parent position's score or redistribute their
probability among the searched moves. Score every leaf for the original mover.

## When a trap works

In [ChessMog's September count](https://chessmog.com/openings/traps/study),
White played `6.Bg5` in 3,193 of 34,311 Stafford Gambits that reached
`5...Bc5`. Black replied `6...Nxe4` in 46.5% of those 3,193 games.
That's one named reply. [Chessmate's London example](https://www.trychessmate.com/blog/chess-opening-traps-lichess-data)
shows how much the definition matters. After `4...Qxb2`, 42% chose a
reply worth at least three pawns. Another 49.8% played `5.Nb5`, which
kept a smaller advantage.

Extend the [v5 counts](v5-experiments.md#human-moves) by reporting how
often players take the bait, how often a reply follows and how often
that reply keeps the gain. Show the joint rate per opportunity too.
Count every reply within five points of best on the 100-point engine scale.
Check how many labels change with a deeper search. Record flags and resignations
separately. These counts cannot establish the benefit of setting a trap.

## How much time a move costs

[Russek et al., sections 5.2 and 5.3](https://cocosci.princeton.edu/papers/RussekThinking2025.pdf#page=13)
found that people thought longer when a depth-15 search saw a larger
cost to playing Stockfish's depth-1 choice. The association grew with
increment and starting time. Test this gap against recent pace alone.
Separate forced moves from checks with multiple replies.

[Dziwniel and Lu, section V.C](https://arxiv.org/pdf/2611.33106#page=4)
report a mean absolute error of 2.43 seconds when weighting think times
by each legal move's probability. The 2.33-second result uses the actual move.
Their [model](https://raw.githubusercontent.com/Prof-it/temporal-chess-model/main/model.py)
predicts a time distribution for each candidate. They did not evaluate
the timeout head. Simulate elapsed time on each played branch, then add
the increment. For live forecasts, apply the [flag risk](v62-clock.md)
before branching. A displayed zero still allows a move.

## What earlier games add

[Maia4All, Table 1](https://arxiv.org/pdf/2507.21488#page=8) tested 110
unseen blitz players. Given 800 earlier positions per player, the model
predicted 53.22% of moves correctly when initialized by similarity to
other players and 52.49% when initialized by rating. The study skipped the first
ten plies and positions with either clock below 30 seconds.
The [released version](https://github.com/CSSLab/maia4all#released-extensions)
also mixes personal and population predictions equally at 800 positions.

Compare a player's past mistakes and pace with peers facing similar
positions in the same time control. Test whether those differences
predict later mistakes, flags and final points separately. Keep players
with no history in the comparison and report coverage by history size.

## What a network adds to Stockfish

[CHOMP's inputs](https://raw.githubusercontent.com/ChessDS/chessds-chomp/main/chessds_chomp/result_inputs.py)
include Stockfish history, a model's probability of playing the engine's
choice and neural win, draw and loss forecasts. A [LightGBM classifier](https://raw.githubusercontent.com/ChessDS/chessds-chomp/main/chessds_chomp/models.py)
combines them. Training covered classical games between players rated
at least 2400. The [published comparison](https://github.com/ChessDS/chessds-chomp#result-forecast)
scores three outcomes against standalone networks. It lacks an
engine-only control.

[Allie, section 3](https://proceedings.iclr.cc/paper_files/paper/2025/file/0ef1afa0daa888d695dcd5e9513bafa3-Paper-Conference.pdf#page=4)
trains a shared transformer to predict the next move, thinking time and
game result. Test whether those extra training targets help a small
network predict points. Hold clocks, ratings and evaluation history fixed
when testing board inputs. Add the network's forecast to a recalibrated
v6.1 using games the network never saw. Compare paired game-weighted
loss for points and score draws separately.
