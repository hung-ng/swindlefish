# What to try after Swindlefish v4

20 December 2026. Code at `5c2808b`. These are research results and proposed
experiments. The [default curve](../app/src/model/curve.ts) remains v2.

I'd keep [v4](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md)
as the model to beat. I'd change which games we learn from and how we score
the position after a move before spending more time on deeper searches.
A new month sampled the old way can pass while both problems survive.

| Priority | What to try | Why now |
|---|---|---|
| First app change | Score the new position for the player about to move. Keep grades separate. | Loss fell from 0.56528 to 0.55873 in replay. |
| First training change | Sample before checking for engine tags. Learn a pregame estimate across all games. | Filtering on analysis reversed which opening model won. |
| Before release | Match numerical precision and browser searches. Test time forfeits and clock changes. | Even the same trees can give different scores. |
| Next inexpensive models | Add signed rating gap, mate distance and board threats. Fit a separate draw forecast. | All showed value in validation. The rating gap needs the broader sample. |
| Next expensive experiment | Compare clock-aware and clock-blind networks, then test how likely humans are to find safe moves. | The earlier lookahead test used a weaker baseline and only 61 test games. |

Swindlefish estimates the player's share of the point at stake. A win pays
one, a draw half and a loss zero. Unless a table says otherwise, log loss
scores that forecast with draws worth half. Lower is better. All differences
below come from scoring the same examples within each experiment. They
cannot be added across experiments.

## Which games are missing?

The [extractor](../research/scripts/extract_games.py) skips games without an
engine evaluation tag. The [app](../app/src/lichess/api.ts) asks for recent
games and can [analyze them itself](../app/src/review/lazy.ts). How much does
the distinction matter?

I drew 457,572 distinct games from the [Lichess rated standard archive](https://database.lichess.org/#standard).
Only 47,871 had an evaluation tag. I kept the tagged and untagged games
together, then compared forecasts just after White's first move. At that point
v4 is active, the only move in the history is known, and the same board can
appear in thousands of games. I used the same evaluation for everyone who
played a given move. No game's own annotations went into its forecast.

The higher-rated player's score when the ratings differed by more than 250
points looked like this in July 2026.

| First move or sample | Games | Actual points | v4 | Ratings alone |
|---|---:|---:|---:|---:|
| All first moves | 6,644 | 81.9% | 51.1% | 81.7% |
| With engine tags | 1,322 | 50.8% | 53.0% | 81.1% |
| Without engine tags | 5,322 | 89.6% | 50.6% | 81.9% |
| 1.e4 | 3,691 | 81.6% | 52.0% | 81.9% |
| 1.d4 | 1,495 | 82.5% | 50.5% | 81.8% |
| Other first moves | 1,458 | 82.2% | 49.1% | 81.3% |

The tag and opening groups overlap. The large gaps account for 3.0% of the
223,577 July games with both first clock readings equal to base time.
Across the much larger group within 100 rating points, v4 predicted 52.2%
for the favorite and the favorite earned 52.8%, excluding ties in rating.

I fitted a logistic curve with just an intercept and White's rating minus
Black's, divided by 400, on 223,946 April games. Which model wins in July
depends on which games we keep.

| July opening sample | Games | App v2 | v3.4 | v4 | April rating curve |
|---|---:|---:|---:|---:|---:|
| All | 223,577 | 0.69621 | 0.68998 | 0.68931 | 0.67998 |
| With engine tags | 22,537 | 0.69503 | 0.69209 | 0.68607 | 0.70230 |
| Without engine tags | 201,040 | 0.69634 | 0.68974 | 0.68967 | 0.67748 |
| Rating gap up to 250 | 216,933 | 0.69481 | 0.69195 | 0.68840 | 0.68643 |

Three checks make the opening result hard to dismiss.

* On the identical 1.e4 board with a gap over 250, v4 still predicted
  52.3% with an even evaluation and 52.2% at +0.40 for White. The main run
  used +0.18. Underestimation held for either color, in each of eight July
  windows, and in April. Fitting on April 1.e4 alone gave 81.3% in July.
* I matched July 1.e4 games on base time, increment, 50-point gap bands,
  200-point average rating bands, favorite's color and tournament indicator.
  Of 740 tagged games with gaps over 250, 432 had untagged comparisons.
  Weighting by the tagged counts in those groups gave 43.4% versus 89.0%.
  The unmatched games and unobserved differences still matter.
* Removing the full-clock and opening restrictions entirely, the favorite
  earned 46.4% in 3,589 tagged games and 89.9% in 13,568 untagged games
  with gaps over 250 across both months. This check only compares results.

The tag carries information about how a game ended. These observations
cannot tell us why someone requested analysis or which games a Swindlefish
user will pick. They also cannot establish the size of the effect deep in
a Lichess game. Training a stronger learner on the same filter could make
it better at predicting that selected population.

### What I would change

1. Draw games by game ID before looking for analysis. The existing
   [parser](../research/swindlefish/data/games.py) already accepts
   `require_eval=False`. Re-score the same positions and their history with
   identical searches for both groups. Never give the forecast a flag that
   reveals someone later requested analysis.
2. Fit a starting expectation from all games using rating gap, rating level,
   color, time control and any available pregame rating uncertainty. Let a
   second model update it as the board, clocks and pace become informative.
   Compare against a direct all-game v4 refit and a mixed model that uses
   tagged data for training and calibrates on a representative sample. Let
   the data tell us how fast ratings should lose influence.
3. Keep December for a blind comparison. Include both kinds of game, retain
   the old tagged benchmark for continuity, and report user-selected reviews
   separately if available. A model that wins on tagged games alone has
   passed only the narrower test.

## The position after a move deserves its own forecast

[Move grading](../app/src/review/grade.ts) changes the evaluation and checks
the new board for mating material. It holds the mover, clocks and history
features fixed. That lets a grade isolate a move's evaluation change.
The [timeline](../app/src/review/timeline.ts) also uses that number for the
position now on screen. A queen may just have disappeared, the mover may
have spent half their time, and the other player now has the move.

I replayed 60,329 nonterminal transitions in 7,593 validation games.
I compared the final points earned by the player who just moved against
four forecasts. Each one uses the same evaluation of the resulting board.

| Inputs for the forecast | All transitions | Mover left with at most 10 seconds |
|---|---:|---:|
| Current grade's after-score | 0.56528 | 0.42054 |
| Update remaining time and clock share only | 0.56586 | 0.41590 |
| Rebuild for the next player but retain the old remaining time | 0.56037 | 0.41587 |
| Rebuild for the next player with the actual clocks | 0.55873 | 0.40033 |

The full change reduced loss by 0.00655. The approximate 95% interval for
the reduction was 0.00553 to 0.00756. The two forecasts differed by more
than five percentage points on 36.8% of moves and by more than ten on 9.4%.
The last column covers 2,439 moves. The intermediate rows are diagnostic
hybrids. Even on 7,952 moves with the same clock reading, the full change
reduced loss by 0.00480.

I'd keep the fixed-input grade and give the bar and game graph the next
position's before-score in the reviewed player's perspective. This needs
no extra search when the [pipeline](../app/src/review/pipeline.ts) already
has that score. Check that successive after and before readings agree
for both colors, even during partial analysis. Preserve the current special
handling of terminal outcomes and resignations. Compare grading methods
separately. Better forecasts alone cannot establish better move grades.

## Time pressure has two separate problems

### Players can run out of time before they play

[Training rows](../research/swindlefish/winprob/history.py) require a move
to have been played. A player who runs out of time on their turn can fall
out of the sample precisely when a forecast is most useful.

I counted turns in all nine validation months with zero increment and an
evaluation available before the turn. The last column adds the final
position of games marked as time forfeits with the corresponding clock.

| Time shown | Played turns | Points on played turns | Extra forfeit endings | Pooled points |
|---|---:|---:|---:|---:|
| 0 seconds | 30,552 | 19.0% | 41,045 | 8.9% |
| 1 second | 107,835 | 22.3% | 46,693 | 15.8% |
| 2 seconds | 142,259 | 25.8% | 15,399 | 23.3% |
| 3 to 5 seconds | 477,989 | 33.3% | 13,139 | 32.4% |

These are sensitivity checks. Clock tags use whole seconds, disconnects happen and
endings need adjudication. For a live position, first predict whether a
move arrives, the player flags, someone resigns or a draw ends the game.
Combine each event's probability with its expected points. For review of
a completed move, keep the conditional estimate. Test zero increment and
increment games separately.

### Giving a player more time can lower the forecast

I repeated the app's [clock substitution](../app/src/model/clockTax.ts)
on 261,972 positions from 134,242 games. The player had at least ten
seconds less than their starting time. I held the past fixed and recomputed
remaining time, clock share and the v3.4 input to v4.

* Adding ten seconds lowered the score by more than one percentage point
  in 16,639 positions, or 6.35%. It lowered it by over five points in 224.
* Restoring the starting clock lowered the score by more than one point
  in 34,868 positions, or 13.31%.
* In [one example after 24 plies](https://lichess.org/QJqyEmxH#24), the app's
  functions scored 49 seconds at 67.8% and 59 seconds at 54.4% using the
  recorded evaluation.

A faster player can have a different style. An observed association between
time and results cannot tell us how the same player would have done with
ten extra seconds. A full clock late in a game can also conflict with
recorded pace. [Summing these estimates](../app/src/review/report.ts) can
count the same earlier time loss on many successive moves.

I'd test a separate clock effect that can only improve as a player's time
increases, with the board and past fixed. Sweep both clocks end to end,
including derived inputs. Check realistic local changes and report the
largest clock-sensitive moments. Reserve claims about points actually lost
for a design that identifies the effect of extra time.

## What another model can learn

I scored 1,123,058 positions from 140,408 validation games, then fitted
small corrections to the frozen v4 forecast. The control got the same
training budget and all 41 v4 inputs plus v4's prediction. Each other
model got that control's inputs and the named extras. I trained the
corrections on November 2025 through April 2026 and compared them on
382,322 positions in 47,801 games from May through July.

| Added inputs | Change in expected-score log loss vs control |
|---|---:|
| Signed rating gap | -0.000678 |
| Color alone | +0.000027 |
| Material sums and differences | -0.000031 |
| Distance to mate | -0.000200 |
| Exposed pieces, king safety, pawn advance, rights and recent moves | -0.000220 |
| All of the above | -0.001005 |

Frozen v4 scored 0.557240, the control 0.557187 and the combined model
0.556182. The combined improvement over the control appeared in all
three months. Its approximate 95% interval was 0.000773 to 0.001237.
Color alone and simple material totals were inconclusive. Geometric
attacks include pinned pieces, so a loose piece here needn't be free
to take. Attacks alone gained 0.000090 and king pressure and shelter
alone 0.000075.

The signed gap helps a tree learn a difference between two ratings that
it already sees separately. I would retest it on the broader sample first.
On tagged games it could also help learn who requests analysis.

Distance to mate is the cheapest chess-specific addition I'd keep.
[ADR 026](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md)
reports titles and mate distance together. The isolated test above needs
no titles. Across the larger validation sample the player with mate in one
earned 96.3% over 8,146 positions against 93.1% predicted. Facing a negative
mate-in-one evaluation, the mover scored 2.4% over 2,973 positions against
5.9% predicted. Preserve the distance the engine or PGN supplied before
the app collapses it to a single large score. Retain mate and mating-material
bounds, then test missed mates by distance, rating and time.

### Distinguish a draw from a risky position

I fitted a second model to predict draws while preserving every v4 expected
score exactly. For expected score `s`, cap the draw forecast `d` just below
`2 × min(s, 1 - s)`. The win probability is `s - d/2` and the loss probability
is `1 - s - d/2`. This lets the existing score stay in place while giving
a player a clearer picture of the risk.

Among May to July positions where v4 gave 47.5% to 52.5% of the point,
how often did the game end in a draw?

| Position | Rows | Observed | Model using v4 score alone | With v4 inputs |
|---|---:|---:|---:|---:|
| First ten plies | 17,627 | 2.0% | 3.9% | 2.0% |
| Ply 60 or later without queens | 1,284 | 33.0% | 3.9% | 32.4% |

On all 382,322 comparison rows, three-outcome log loss was 0.67431 for a
draw model given only the v4 score, 0.65830 with just ply and both queen
counts added, 0.65196 with all v4 inputs and 0.65124 with the extra
features above. This is a different metric from expected-score loss.
The simple version gets most of the gain. Test it on games without prior
analysis, particularly time forfeits, repetition and drawn endings. A
three-way forecast would also let someone who needs a win value a sharp line
differently from someone who needs a draw.

### Reopen the Chess.com result with clean ratings

[ADR 026](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md)
found that the rating in exported games could reveal the result. Its
site-specific model had learned from those ratings. Testing that model
with clean ratings cannot settle what training on clean ratings achieves.

I used the project's [recovered pregame ratings](../research/scripts/chesscom_check.py)
where both players were available. I fitted on 4,309 games and reused the
4,341 judging games with no players shared between halves. I compared four
small adjustments. The best used the log odds of v4, the signed rating
gap, a gap term that fades with ply, a gap term for games with at most
120 seconds of base time, and an interaction between ply and v4 log odds.

| Rating information at scoring time | v4 loss | Adjusted loss | Worst decile error before and after |
|---|---:|---:|---:|
| Both pregame ratings recovered | 0.56493 | 0.56171 | 2.58 to 1.60 percentage points |
| Project's one-player archive approximation | 0.56486 | 0.56184 | 2.47 to 1.79 percentage points |

For gaps over 250 and plies 31 to 60, the favorite earned 87.6% against
72.2% predicted by v4 and 86.7% after adjustment. That's only 459 positions
in 149 games. On the first ten plies in this gap group the adjustment
overshot and loss got slightly worse. Plain recalibration of the score
alone changed overall loss by only 0.00016.

The approximate interval for the change with the app approximation spans
zero, from -0.00612 to +0.00009. The same players recur, the judging set
has been used before and the games with missing ratings aren't covered.
Repeat on fresh players with the actual information the app has. Check
missing archives separately. Never reconstruct a rating from the result
of the game being predicted.

## Which rejected ideas deserve another run?

### A human's chance of finding a safe move

I reproduced [ADR 023](decisions/023-one-move-human-lookahead-adds-nothing.md)
on its 20,006 usable positions in 309 games. The [probe](../research/scripts/lookahead_probe.py)
sends its own engine commands. It skips the per-position reset used by
[the Maia wrapper](../research/swindlefish/engines/maia.py).

I reran every Maia policy with a reset and kept the original Stockfish 19
searches. In 10,507 rows at least one move probability differed from the
cache by more than 0.0001. In 5,920 rows the probability of finding a
safe move changed by more than one percentage point. Here a safe move
scores within 0.05 of the best searched move on the probe's scale.

On 800 rows, adding just the reset to the original command sequence
reproduced the fresh probability differences exactly. Running without
the reset also differed from the old cache on some rows. That makes
the old answers sensitive to engine state or call order. It doesn't
identify a cause for every changed row.

| Model | Original 61-game test loss | Better than control across 50 splits | Mean loss change |
|---|---:|---:|---:|
| Original logistic control | 0.60507 | | |
| Full lookahead with cached policies | 0.60690 | 38 | -0.00086 |
| Full lookahead with resets | 0.60729 | 36 | -0.00064 |
| Safe-move probability alone with resets | 0.60412 | 44 | -0.00055 |
| Safe-move fraction with uniform move weights | 0.60519 | 32 | +0.00001 |

The original candidate still fails its original test. The 50 splits
overlap and include the original. They show sensitivity to the choice
of games. The control predates v4. I'd retest the single probability
against v4 on fresh games, with a uniform-move control. Score the likely
human moves even when they fall outside Stockfish's top 20. The old probe
gave every unsearched move the worst searched value.

### A narrow win can be hard even when the move looks obvious

[ADR 019](decisions/019-maia-entropy-carries-no-outcome-signal.md) found
little use for entropy alone. Entropy measures how spread out Maia's
predicted moves are. The other variable, `k`, counts moves that preserve
a winning evaluation. The original joint fit looked promising on its
training rows. I tested whether it held on unseen games in the corrected
sample, with five folds grouped by game and 20 choices of the folds.

| Inputs | Log loss for giving up the win on the next move |
|---|---:|
| Constant | 0.23668 |
| Entropy alone | 0.23736 |
| Log of holding move count | 0.19590 |
| Log of holding and legal move counts | 0.19401 |
| Log of holding move count and entropy | 0.18289 |

There were 94 throws among 1,487 positions from 405 games. Predicting
a mistake on the next move and predicting the game result are separate
tasks. [ADR 020](decisions/020-fitted-narrowness-adds-no-outcome-accuracy.md)
and [the alignment correction](decisions/022-eval-alignment-defect.md)
still give good reasons to skip a full search merely to add `k` to a
score. I'd test an immediate mistake warning using safe-move probability,
clock pressure and how much the tempting mistakes cost. Then measure how
often the opponent actually punishes each mistake.

### A trap needs two people

[ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) corrected
a rank that had been read from Maia and attributed to Stockfish. Among the
188 selected traps, 30 tempting replies were outside Stockfish 19's top
three and 19 were outside its top ten. The corrected ranks reopen a
question about human choice. They don't establish that people fell for
the traps or scored more by setting them.

[Jansen](https://journals.sagepub.com/doi/10.3233/ICG-1993-16102) induced
more human errors in queen versus rook endings. [Salamone's bot experiment](https://blog.lukesalamone.com/posts/winning-faster-than-stockfish/)
won faster against Maia, where Stockfish already won every game.

On [ADR 024's 30 positions](decisions/024-divergence-flag-read-maia-not-stockfish.md),
replace the bait's payoff with the best defense's payoff, hold reply weights
fixed and count traps leaving the top three. Vary Stockfish leaf depth
independently. Select fresh traps without Maia. Measure how often humans
take the bait and how often the other player finds the refutation.
Players choose which traps to try, so observed results confound skill with choice.
To claim a points gain, randomly assign comparable players to continue
from the trap or the engine alternative with equal clock budgets.

## What I'd borrow from other chess models

### Does a network that sees the board and both clocks help?

[ChessMimic, Table 9](https://arxiv.org/pdf/2606.04473#page=15) reports
0.5647 expected-points log loss against 0.6231 for a model with ratings,
clocks and material on April 2026 Lichess blitz. The baseline lacks a
Stockfish evaluation. The study sampled one ply per game, so comparing
its numbers directly with v4 would also change the mix of positions.

[Dziwniel and Lu, Table I and Figure 1](https://arxiv.org/pdf/2611.33106#page=4)
added time control, both clocks and eight plies of thinking time. Below
5% of base time, move accuracy rose 1.93 percentage points at 1200 to
1500 and 2.66 at 2100 to 2500. On their time trouble probe, humans
blundered 11.6% of the time, the timed model 11.4% and its time-blind
twin 9.5%. Their model classified the final win, draw or loss correctly
64.9% of the time versus 60.8% for its twin in
[Table II](https://arxiv.org/pdf/2611.33106#page=5).
That still leaves the calibration of individual positions open.

[Chessformer and Maia-3](https://arxiv.org/pdf/2605.19091#page=5) cut off
games at the first clock under 30 seconds in their data preparation.
That's a reason to measure their accuracy in scrambles separately before
using their predictions for Swindlefish.

Start with the [two 23M checkpoints trained for one million steps](https://huggingface.co/holymolyyy/temporal-chess-model).
Compare v4 alone and v4 with each model's expected points added separately.
This bypasses the MultiPV search in
[ADR 023](decisions/023-one-move-human-lookahead-adds-nothing.md). The
[training code](https://raw.githubusercontent.com/Prof-it/temporal-chess-model/main/train.py)
orders the classes loss, draw, win. Check both colors and use only moves
and clocks recorded before the decision.

Calibrate all three on the same games. Judge on identical plies from
a fresh month using the app's Stockfish settings. Bootstrap paired log
loss by game. Check calibration under ten seconds and below 1200, outside
the paper's rating range. Test offline first. The [default model](https://github.com/Prof-it/temporal-chess-model#install)
alone adds an 89 MB download. If the larger model earns its keep, train
a smaller one to predict its output alongside the human result. Compare
that smaller model with one trained only on human results.

### Which wins slip away?

In solved endings, [Anderson et al., Table 2](https://arxiv.org/pdf/1606.04956#page=9)
got 73% accuracy from the fraction of legal moves that worsen the theoretical
result on a balanced blunder test. [Salant and Spenkuch, Figure 4](https://www.kellogg.northwestern.edu/Faculty/salant/personal/Papers/Complexity.Satisficing.Theory.Evidence.%20Salant.Spenkuch.pdf)
found that the shortest forced mate still predicted errors at fixed counts
of winning, drawing and losing moves.

Start with six pieces or fewer and at least one winning and one nonwinning
move. Compare those counts alone and with tablebase distance to mate,
split by rating and clock. Measure how often the mover gives up the win
on this turn, then test the gain over v4 on final points. Treat an engine's
mate announcement and an exact tablebase distance as separate inputs.
A shallow search can miss a mate.

### Are earlier games worth fetching?

[Personalized Maia, Table 2](https://www.cs.toronto.edu/~ashton/pubs/maia-individual-kdd2022.pdf#page=6)
predicted fewer moves correctly than standard Maia at 1,000 games and more at 5,000.
[Rokach and Shapira](https://link.springer.com/article/10.1007/s10489-026-07131-2)
found player identity improved blunder ranking on players selected partly by
blunder frequency. In a [second-game forecast](https://github.com/simonlazarus/Better-Chess-Matchmaking-with-AI#results),
most of the improvement over an approximate Glicko baseline survived
removing first-game moves. The project inferred new accounts from a 1500 rating.

Use earlier games already downloaded for the reviewer in the same time
class. Add game count and rating trend to v4, then prior pace and timeout
rate. Give players with few games more of their peers' average. Shuffle
histories within rating and experience bands as a control. Hold out players
and report coverage including empty histories. Require verified pregame
ratings because Chess.com exports can reveal the result.
The [game records](../research/swindlefish/data/games.py)
need player identifiers and dates for this test.

## Make the comparison trustworthy

I would address these issues before selecting another winner.

* Match numerical precision. The [training code](../research/scripts/build_history_rows.py)
  converts history to 32-bit floats. The app computes those inputs at
  double precision. On the 261,972 clock examples I reconstructed the
  fractional features from the original histories and checked that they
  rounded back to the stored inputs. The same model changed by over one
  point in 7,598 positions and by up to 8.74 points. Small rounding
  differences can cross tree thresholds. Choose one representation for
  training, evaluation and serving, then test cases close to thresholds.
  This measures disagreement. Accuracy needs a separate test.
* Run a small end-to-end benchmark. The [Lichess rescorer](../research/scripts/rescore_games.py)
  and [Chess.com scorer](../research/scripts/score_chesscom.py) request a
  single line. [Review](../app/src/review/lazy.ts) requests 20 on the
  reviewed player's turns and one elsewhere. The [browser engine](../app/src/engine/stockfish.ts)
  resets and starts from a FEN. Compare the same game reviewed as either
  color. Track evaluation changes, flag and grade changes, time and memory.
  Test deeper searches only where shallow depths disagree or the top moves
  change order. An unsuccessful source flag experiment leaves this open.
* Measure the first turn and hypothetical lines separately. They currently
  [fall back to v3.4](../app/src/model/curve.ts). Compare the opening prior,
  a small model trained without history and a version trained with missing
  history examples. Never invent a think time for a hypothetical move.
* Report both a typical game and a typical decision. Sampling at most eight
  positions gives long games less weight per decision. On my validation
  sample, weighting sampled positions back to all eligible turns raised
  the largest absolute error across the same ten forecast groups from
  0.29 to 1.99 percentage points. Choose the weighting before judging.
* Compare the actual app v2, the aligned v2 refit, v3.4 and v4 separately.
  [ADR 022](decisions/022-eval-alignment-defect.md) explains why the
  [README's historical 0.575](../README.md) used information unavailable at
  decision time. ADR 026 compares with a refitted v2. All opening results
  here use the app coefficients for v2.
* Freeze the candidates before reading a new month's results. Report loss,
  forecast versus observed points, and uncertainty by site, rating gap,
  phase, clock, time control and analysis status. Pair by game and repeat
  with unseen players. Keep scores within material bounds and check that
  improving the engine evaluation cannot lower the forecast. Measure move
  warnings separately against next-move mistakes.

## How I ran the checks

These are exploratory results at one code revision. There were many
comparisons. The approximate 95% intervals use paired loss differences
summed within games for the standard error. They don't adjust for
multiple comparisons or repeated players. April and July overlap v4's
training months. The new game IDs do not overlap the corresponding local
v4 game files. I did not use December games or rerun the original v4
one-shot test.

| Analysis | Sample and method | Scripts in the accompanying archive |
|---|---|---|
| Opening | Eight spaced windows per month at phase 0.327. Project header filters, standard start, parseable time control and first move, two clock tags in the first 420 move-text characters. For forecasts require positive base time and both readings equal to it. Use each move's April training-window median from phase 0.5. | `fresh.py`, `openings.py`, `opening.py`, `transfer.py`, `overall.py` |
| Validation | Every sixth game in phase 0.375 for each month from November 2025 through July 2026. Use the existing sample of up to eight plies per game. | `measure.py`, `features.py`, `chart.py` |
| Extra inputs and draws | Keep v4 fixed. Fit 90 trees with at most 15 leaves each, learning rate 0.07, minimum leaf size 500 and L2 penalty 10. For expected points, fit one weighted correction to the log odds. For draws, fit a classifier. New trees lack production shape guarantees. | `residual.py`, `ablate.py`, `draw.py` |
| After a move | Every 111th validation game. Sample up to eight eligible adjacent pairs with the project sampler, seed zero. Use recorded server evaluations. Each side has a pawn, rook or queen after the move, so material bounds cannot bind. | `bar.py`, `decompose.py` |
| Clock and precision | Every third eligible sampled position with the same material condition, after the ten-second filter. Use the reconstructed double-precision results for clock changes. The forfeit check uses all nine validation files. | `measure.py`, `checkprep.py`, `precision.py`, `turns.py` |
| Cross-check | The exported tree file matched the app. The TypeScript parser, review and scoring functions agreed within 0.000000001 on 144 paired readings, 148 opening cases across three curves and 126 clock cases. This tests scoring with supplied evaluations. Live browser search remains untested. | `check3.cjs` |
| Chess.com | Existing player-separated halves, restricted to games with both pregame ratings recoverable. Fit with clean ratings and freeze the adjustment for the archive approximation. | `transfer.py`, `proxy.py` |
| Human play | Original Stockfish searches, corrected Maia entropy sample, and a new Lc0 policy run on the original lookahead positions. | `entropy.py`, `revisit.py`, `maia.py`, `isolate.py`, `clean.py` |

The local archive includes the scripts, logs and opening chart. Its
`run.sh` expects the checkout's installed dependencies, trusted model files,
research caches and Maia weights. It fetches the public opening sample
when the windows are absent. I ran the packaged opening scripts again on
the saved windows. Both sets of opening totals and the chart data matched
the original runs exactly.

The focused project checks passed on `5c2808b` with this note as the only
working tree addition outside ignored research data. The app suite ran
57 tests. The research suite ran 68 tests and reported one warning about
using the logical CPU count.

```sh
(cd app && npm test -- src/model/winprobV4.test.ts src/review/grade.test.ts src/review/timeline.test.ts)
.venv/bin/python -m pytest -q research/tests/test_build_history_rows.py \
  research/tests/test_games_history.py research/tests/test_winprob_trees.py \
  research/tests/test_maia.py research/tests/test_windows.py research/tests/test_winprob_guard.py
```
