# Which won endgames slip away?

Use move counts to explain difficult turns. They helped predict when a player would give up a forced win on the next move. We found no clear gain for v6.1's final score once it had the same clock and board inputs.

Of 102,000 held-out games, 4,047 reached a position with at most five pieces and a forced win that the mover could spoil. On their first such turn, 305 players moved to a draw and 24 to a loss. They still won 104 of those 329 games. Players who kept the win on the board won 2,884 of 3,718 games.

| Mover's situation | Games | Gave up the win this turn | Won the game |
|---|---:|---:|---:|
| All qualifying turns | 4,047 | 8.1% | 73.8% |
| One winning move | 729 | 24.4% | 63.5% |
| Two to four | 609 | 12.3% | 69.1% |
| Five or more | 2,709 | 2.8% | 77.7% |
| Under 3 seconds | 331 | 10.9% | 41.4% |
| 3 to 9 seconds | 732 | 9.8% | 63.1% |
| 10 to 59 seconds | 1,518 | 7.8% | 78.0% |
| At least 60 seconds | 1,466 | 7.0% | 82.2% |
| Below 1200 | 529 | 9.3% | 67.5% |
| 1200 to 1599 | 1,215 | 8.0% | 74.4% |
| 1600 to 1999 | 1,504 | 7.6% | 74.3% |
| 2000 or higher | 799 | 8.6% | 76.3% |

When only one move won, players missed 33.3% of quiet moves and 16.9% of checks, captures or promotions. With at least ten seconds left the rates were 31.8% and 14.8%.

Under three seconds, 253 of 331 games ended in a time forfeit by either side. With a minute or more the figure was 103 of 1,466. The groups differ in material and time control. These comparisons cannot tell us how much a player would gain from extra time.

## What exact information added

Each row compares the same held-out games before and after adding the indicated inputs. Lower log loss is better.

| Forecast | Added input | Before | After | Change and 95% interval |
|---|---|---:|---:|---:|
| Keep the win this turn | Counts beyond context | 0.25788 | 0.22679 | −0.03109 [−0.03918, −0.02294] |
| Keep the win this turn | Which checks, captures or promotions win | 0.22679 | 0.21902 | −0.00776 [−0.01114, −0.00449] |
| Win the game | Counts beyond context | 0.47299 | 0.47006 | −0.00293 [−0.00502, −0.00085] |
| Final points | Counts beyond v4 and context | 0.35128 | 0.35059 | −0.00069 [−0.00152, +0.00014] |
| Final points, 1,347 November games | Counts beyond v6.1 and context | 0.34442 | 0.34425 | −0.00017 [−0.00120, +0.00090] |

V4 alone scored 0.39230 and v6.1 alone scored 0.35606 on their respective samples. Recalibration and game context accounted for most of the gain in each case.

In 2,388 three- or four-piece endings, players won 93.3% with mate in one and 67.5% with mate in eleven or more. Adding exact distance to move counts changed final score log loss by −0.00615 [−0.00969, −0.00253]. With context and Stockfish's mate estimate already included, the change was −0.00150 [−0.00326, +0.00034]. Exact distance showed no clear gain for the immediate mistake.

## What we measured

We screened 646,000 [Lichess rated standard games](https://database.lichess.org/) across 152 [v6](v6-reproduction.md) and [v6.1](v61-reproduction.md) windows, including reserves. We fit on 21,927 qualifying games from January through August 2026 and tested on September through November. In 3,480 test games both players were absent from this fit. Other studies have used these months. December stays reserved.

Each game contributes one played turn. We exclude positions with castling rights and unplayed turns ending in resignation or timeout. Later time forfeits count toward the final result.

We probed [Syzygy](https://python-chess.readthedocs.io/en/latest/syzygy.html) locally before and after every legal choice, reversing the successor's sign for the mover. Positive means forced mate, zero means draw and negative means the opponent can force mate. We ignore repetitions and fifty-move claims. A +1 counts as a theoretical win even though the defender can claim a draw with best play. Thirteen positions across both periods had a +1 or −1 before or after a legal choice. Syzygy assumes a fresh counter, so actual claims could affect other positions too.

We repeated selection with at most four pieces for [Gaviota](https://python-chess.readthedocs.io/en/latest/gaviota.html), which gives half-moves to forced mate against the longest defense. Games can enter both samples on different turns.

## Forecasts

Context includes prior whole-second clocks, ratings, time control, material, check status and counts of legal moves and of checks, captures or promotions. Each move counts once in that last group. Table inputs include counts of wins, draws and losses, the share that win and an only-move indicator. We separately test which checks, captures or promotions win.

We fit ridge logistic regressions to move preservation, game wins and points with draws worth half. The [scoring script](../research/scripts/followups/next_endgame_report.py) standardizes on training games. Paired 95% intervals resample test games 2,000 times, conditional on the fits. Repeated players, shared windows and multiple comparisons limit precision.

Classical Stockfish 16 searched the position and ten preceding plies at depth 6, one thread and a fresh 1 MB hash. We recalibrated each frozen score with and without table inputs on the same qualifying positions. The v6.1 adjustment fits on September and October and tests on November alone because v6.1 used the earlier months in development. These results do not establish a gain at browser depth.

## Reproduce

Start with the [v6 archive windows](v6-reproduction.md), [v6.1 windows](v61-reproduction.md), Stockfish 16 at `data/v5/Stockfish-sf_16/src/stockfish` and `data/v34_report.json`. The two sampling scripts create the windows if missing. The fetch step checks about 424 MB of [Lichess table files](https://tablebase.lichess.ovh/tables/standard/) against the published lists. Probes run locally. Keep game records and caches under `data/next/endgame/`.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=1
python research/scripts/sample_v6.py
python research/scripts/sample_v61.py
python research/scripts/followups/next_endgame_fetch.py
python research/scripts/followups/next_endgame.py
python research/scripts/followups/next_endgame_report.py
python -m pytest research/tests/test_next_endgame.py
ruff check research/scripts/followups/next_endgame*.py research/tests/test_next_endgame.py
```

The [aggregate report](next-endgame.json) gives raw counts and paired log losses. Each change lists the estimate followed by the lower and upper bounds. Use a fresh cache after changing imported replay code or table files.
