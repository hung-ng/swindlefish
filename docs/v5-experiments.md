# Swindlefish v5 experiments

20 December 2026. [Original investigation](human-chess-evidence.md) · [Measurements](v5-results.json) · [Frozen inputs](v5-freeze.json)

**Keep v4 as the benchmark.** The new review code can stand on its own. I would
keep v5 optional and test Maia as a warning about the next decision. Neither
the new trees nor the neural blend consistently beat v4 on new games.

## What changed in the app

The bar now scores the actual board after a move, including the next side to
move, updated clocks and available history. It converts that forecast back to
the reviewed player's perspective. The move grade still asks what the move cost
with the previous clocks and history held fixed. Final results override the bar
for decided endings. V4 tree inputs now use the precision of the training rows.

The clock comparison moves the player's clock up to ten seconds toward the
starting clock, so a surplus earned through increment can count as a benefit.
It holds the move history fixed. The game report averages effects per decision
and the account report weights timed games equally. This is a sensitivity
estimate. It cannot establish how a person would have played with extra time.

V2 remains the default. Build the optional version with
`cd app && VITE_SWINDLEFISH_CURVE=v5 npm run build`. V5 estimates pregame
points, uses the distance to mate from PGNs and searches, and adds win, draw,
loss and flag estimates to the move detail. An old engine cache entry lacks
mate distance, so the cache version changed. The tree models use v3.4 when
the required history is missing. The opening estimate is specific to the
standard starting board. It uses Lichess data for both sites. The neural and
Maia experiments run offline and add no model downloads to the app.

## Game forecasts

Log loss measures expected points with wins worth 1 and draws worth 0.5.
Lower is better. Each row compares the same played decisions after at least
one move. These are the app's v2 coefficients and the exported v4 and v5 trees.
The interval is for v5 minus v4. A negative difference favors v5.

| Sample | Games | Positions | v2 | v3.4 | v4 | v5 | Approximate 95% interval |
|---|---:|---:|---:|---:|---:|---:|---:|
| November, depth 8 | 1,200 | 9,577 | 0.60204 | 0.58870 | 0.58777 | 0.58568 | −0.01055 to +0.00637 |
| Separate November sample, depth 12 | 320 | 2,543 | 0.59775 | 0.58765 | 0.58098 | 0.58467 | −0.00944 to +0.01682 |
| Unseen Chess.com players, depth 12 | 480 | 3,815 | 0.59105 | 0.57913 | 0.57276 | 0.57243 | −0.00793 to +0.00729 |
| Earlier Chess.com test split | 4,341 | 34,611 | 0.58761 | 0.57285 | 0.56492 | 0.56208 | −0.00620 to +0.00053 |

The depth-8 average hides a split. V5 gained 0.00817 on 1,071 games without
prior analysis and lost 0.04827 on 129 with analysis. On the separate depth-12
sample it was almost tied without analysis and lost 0.04190 on just 26
analyzed games. People choose which games to analyze after seeing what
happened. Using that choice to change a live forecast would risk leaking the
result. I used it only for evaluation.

The pregame model beat an even score in all three new samples. Its loss
was 0.68395, 0.68715 and 0.68612 respectively, against 0.69315. It is an
opening prior. It does not grade White's first move.

## Data and model

* The new Lichess sample contains 6,000 distinct eligible games. I took
  250 per window in eight spaced windows per month in April, July and
  November 2026. I ordered games by a hash of the game URL before looking
  for analysis, kept standard games with clocks and cleared the supplied
  evaluations. Of the 6,000 games, 604 had evaluation tags. The April and
  July samples had no game IDs in common with the local v4 files for those
  months. This design still selects games with complete clocks.
* I scored 1,200 games per month at depth 8. April and July supplied
  19,128 played positions for calibration. The separate 320 November games
  came from the next 40 games per window. The smaller 56-game and eight-game
  search checks in the results overlap the first sample. Repeated searches
  add no independent games.
* The v5 score and draw trees used 1,123,058 positions from 140,408 analyzed
  games from November 2025 through July 2026. These were previously used
  for v4 validation, so they count as training data now. The new sampling
  changes calibration and timeout training. **The base trees still depend
  on analyzed games.** A larger full retrain on unselected games remains
  an open experiment.
* Features include the average rating, lagged evaluations, pace, material,
  attacked and undefended pieces, cheaper attackers, king pressure, adjacent
  pawn cover and pawn advancement. Positive slopes preserve the ordering of
  engine evaluations. More own time or less opponent time cannot reduce the
  forecast with other history fixed. Separate calibrators learn the signed
  rating gap by game phase and speed. The opening prior uses 457,572
  eligible April and July headers.
* The Chess.com calibrator used 34,359 positions with pregame ratings. I
  reserved another 500 eligible games without reusing either username from
  the earlier stratified samples or within the new set. Both ratings were
  recoverable for 480 games. With the app's approximation of one opponent
  rating, the fresh v4 and v5 losses were 0.57280 and 0.57273.
* Player history used only earlier games in the same time class. A count
  and a recent rating trend, shrunk toward zero for short histories, changed
  loss by +0.00014 on the 480 fresh games. Shuffling whole profiles within
  rating bands gave +0.00159. There is no case here for collecting personal
  history in the app.

## Time and draws

The score trees learn from turns with a played move. A separate classifier
estimates the chance of flagging before moving. It trained on 157,578 turns,
including 759 inferred flags. I added an unplayed turn when the next player
lost or drew on time. Termination tags can also reflect disconnections.
When the opponent cannot mate, a flag produces a draw.

V5 caps draw probability at twice the smaller of expected score and its
complement. It then calculates wins as expected score minus half the draw
probability. The live forecast mixes that distribution with the outcome
of an immediate flag. The move grade conditions on a move being played.

| Sample | Observed flags under 3s | Predicted | Observed draws on played turns | Predicted |
|---|---:|---:|---:|---:|
| November, depth 8 | 19.4% | 23.7% | 4.0% | 3.1% |
| Separate November games | 22.7% | 27.9% | 3.5% | 3.1% |
| Fresh Chess.com | 28.1% | 21.9% | 5.5% | 3.7% |

The flag adjustment alone changed loss by +0.00059, +0.00048 and −0.00030
on the respective samples, weighting back to all decisions. The model
underestimates draws and the direction of flag error changes across sites.
I would recalibrate both on more unselected games before making them standard.

## Human moves

For 1,585 November decisions with at least two legal moves I searched every
move with Stockfish 16 at depth 7. A move counted as safe if its converted
engine score stayed within five percentage points of the best move. The
target was whether the player chose an unsafe move. This is a shallow
engine label and differs from the app's narrow-win grade.

| Information available before the move | Mistake log loss |
|---|---:|
| Rating, time and engine evaluation | 0.58535 |
| Add the log of the safe move count | 0.55965 |
| Also include the fraction of legal moves that are safe | 0.53580 |
| Use Maia's move uncertainty with the count | 0.50665 |
| Use Maia's probability of finding a safe move with the count | 0.45265 |
| Combine the move measures and a time interaction | 0.44693 |

Maia's safe probability improved on the count by 0.10699, with a paired
95% interval of 0.08476 to 0.12923. Adding the same measure to recalibrated
v4 for the game result made loss 0.00154 worse. A warning could highlight
positions where the moves a human would consider are mostly unsafe.
A separate deeper search should verify the labels before showing such warnings.

I reset Maia before each position and isolated the corrected lookahead cache.
For the trap test I selected at most one move per position with at least 5%
Maia probability and a drop of at least 15 percentage points, ranking by the
product. Of 418 eligible positions, players took that move 38 times. The
opponent found a safe reply in 20 of the 38. This measures uptake and
follow-through in observed games. It does not show that deliberately setting
the trap would have been the best play.

## Search depth and the neural model

On the same 2,543 positions, depth 12 improved v4 by 0.00401 over depth 8
with an interval of 0.00089 to 0.00713. Both used a 16 MB hash. Changing
the depth-8 hash alone from 2 MB to 16 MB made no difference here. Switching
which color got 20 principal variations moved v4 by over five percentage
points on two of 64 sampled decisions. That check used native Stockfish 16.
I have not measured browser search speed or numerical agreement with WASM.

Across 318 diagnostic positions, when depths 4 and 7 disagreed on the best
move, depth 10 changed the depth-7 choice 54.4% of the time. When they
agreed it changed 30.4% of the time. This suggests where to spend extra
search time. It does not establish a gain at a fixed time budget.

I used the paired 23M, one-million-step [clock-aware and clock-blind checkpoints](https://huggingface.co/holymolyyy/temporal-chess-model)
from [Dziwniel and Lu](https://doi.org/10.1109/GEM72276.2026.11747060).
I converted the network's outcome probabilities to expected points and fit
a logistic blend of their log odds and v4's log odds on April and July.
I fitted the v4-only control the same way. This is why the v4 column below
differs from the exported curve above.

| Test | Recalibrated v4 | With clock-aware network | Difference and approximate 95% interval |
|---|---:|---:|---:|
| November, 9,577 positions | 0.58821 | 0.57498 | −0.01324, −0.02046 to −0.00601 |
| Separate 320 games, depth 8 | 0.58605 | 0.58679 | +0.00074, −0.01146 to +0.01294 |
| Same 320 games, depth 12 | 0.58191 | 0.58620 | +0.00430, −0.00792 to +0.01652 |
| Fresh Chess.com, depth 12 | 0.57548 | 0.57669 | +0.00121, −0.00742 to +0.00985 |

On the initial 2,395-position pilot, the clock-blind blend scored 0.56305
and the clock-aware blend 0.55770. Their difference was uncertain. The
pilot is part of the 9,577-position sample. On 186 decisions with at most
ten seconds left in the separate depth-12 sample, the clock-aware blend
scored 0.56022 against 0.50631. Refitting on 2,559 depth-12 positions from
320 April and July games still gave worse point estimates on the separate
Lichess and Chess.com samples. I would keep this network offline.

## Limits and December

The comparisons are exploratory. I sampled up to eight played positions per
game. The results file also weights back to all eligible turns, adds the final
unplayed flags, and reports subsets by rating gap, time, phase and prior
analysis. Approximate 95% intervals use paired losses clustered by game.
They do not account for repeated Lichess players, external model training
overlap or trying many variants.

As of 20 December, the [Lichess archive list](https://database.lichess.org/standard/list.txt)
ends at November. I froze the curves and the original blend, then rehearsed
the broader monthly check offline on the 320 November games. The worst
decile gaps were 3.06, 7.82 and 5.57 percentage points for v3.4, v4 and
v5 respectively. All exceeded the project's three-point threshold in this
small rehearsal. The broader check reuses the project's quantile bins and
disagreement tests. It supplements the original release protocol. No
December games have been read and no release decision follows from November.

[Reproduction commands and December check](v5-reproduction.md)
