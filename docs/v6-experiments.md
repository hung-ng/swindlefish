# Swindlefish v6

20 December 2026 · [Measurements](v6-results.json) · [Frozen weights](v6-freeze.json) · [Previous experiments](v5-experiments.md)

**Keep v6 available for review and keep the published default at v2.**
The broader fit beat v4 in all eight October windows. V4 still did better
on games with analysis tags, a group that matters for a review tool.
The depth-12 sample also missed the project's three-point calibration limit.

Run `VITE_SWINDLEFISH_CURVE=v6 npm run dev` from the app directory.
Open **Why?** on a reviewed move for the pre-move risk estimate. It appears
after the candidate search. Neither the score bar nor the move grade uses it.

## What changed the forecast

I drew games from eight windows in each of ten months of the
[Lichess rated standard archive](https://database.lichess.org/). A hash of
the game URL set the order within each window. Selection required a
finished, standard-start human game with numeric ratings, a usable
time control and a clock after every move. I checked for analysis tags
only after selecting the game. Stockfish 16 rescored all sampled states
from the position before the move, including those with existing analysis.

January through August supplied 256,000 training games and 2,040,336
played positions. September supplied 32,000 calibration games. October
supplied 4,000 test games, including 800 rescored at depth 12. Every
training month contributed 32,000 games. I checked game IDs across splits.
Players can recur. In 1,460 October games both players were new to this
sample. There v6 reduced log loss by 0.0079 versus v4, with a 95% interval
from −0.0160 to +0.0003 for the change.

### Selection and size both mattered

These three fits used the same tree settings, features, search depth and
September calibration procedure. The second matched the first on the
number of games in each archive window. It could include tagged games.
The third used every training game. The table gives log loss on played
decisions. Lower is better.

| Training sample | Games | October, depth 6 | 800-game subset, depth 12 |
| --- | ---: | ---: | ---: |
| Only games with analysis tags | 26,528 | 0.57589 | 0.58788 |
| Sampled regardless of tags | 26,528 | 0.57181 | 0.58033 |
| All sampled games | 256,000 | 0.56713 | 0.57562 |

Broadening the sample reduced October loss by 0.00408 at fixed size.
Increasing the sample then reduced it by another 0.00468. The paired
95% intervals for the changes were [−0.00675, −0.00141] and
[−0.00621, −0.00315]. This isolates two effects within v6. V4 and v5
also differ in features, history length, training period and calibration.

### Comparisons with earlier models

Each row compares the models on identical positions. The target is the
eventual score for the side about to move, with draws worth half a point.
The final column gives the largest gap in percentage points between the
v6 forecast and the actual score across ten prediction groups.

| Sample | Games | Positions | v4 | v5 | v6 | Worst gap |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| October, depth 6 | 4,000 | 31,898 | 0.57841 | 0.57265 | 0.56713 | 1.23 |
| October subset, depth 6 | 800 | 6,383 | 0.59088 | 0.57934 | 0.57577 | 3.64 |
| Same subset, depth 12 | 800 | 6,383 | 0.58861 | 0.57784 | 0.57562 | 3.32 |
| November, depth 12 | 320 | 2,543 | 0.58098 | 0.58467 | 0.58228 | 6.90 |
| Chess.com, depth 12 | 480 | 3,815 | 0.57276 | 0.57243 | 0.56896 | 4.00 |

The change against v4 was −0.01128 [−0.01660, −0.00597] on October
and −0.01299 [−0.02457, −0.00141] on the deeper subset. Against v5
the deeper comparison was inconclusive. V6 gained little from depth
alone on the same 800 games. November and Chess.com were transfer
checks reused from v5. Both intervals against v4 include zero.

The aggregate hides a split. On 3,588 games without tags, v6 improved
from 0.57932 to 0.56345. On 412 with tags it went from 0.57047 to
0.59900, a change of +0.02853 [+0.00372, +0.05334]. Requesting analysis
can reflect what happened later. Routing a forecast by that tag would
use information the player lacked. The largest gains came in games
where the ratings differed by more than 250. With ratings within 100
points, the change was −0.00278 [−0.00594, +0.00038].

Intervals use paired loss differences clustered by game. They measure
test-sample uncertainty conditional on the fitted weights. Repeated
players, training variation, month-to-month variation and multiple subgroup
comparisons call for caution.

### Clocks and outcomes

The pregame fit used game results, the rating difference, speed and
White's advantage. Its October loss was 0.67934 versus 0.69315 for
an even start. V6 now learns rating differences directly in the score and
draw trees. Separate fits adjust scores, draws and timeout estimates for
each site. Chess.com calibration reused v5's pregame-rating sample.
The native score fits used one principal variation at depth 6 with a
1 MB hash and two prior evaluations. The depth-12 check used a 16 MB hash.
Test positions retained ten prior evaluations for the older models.

I sampled two four-ply blocks per game with a random circular offset,
taking every eligible decision in short games. The main estimate weights
sampled positions equally. The per-turn check compensates for sampling
and adds a possible unplayed timeout turn. It gave live losses of
0.57702 for v4 and 0.56490 for v6. The isolated timeout adjustment was
small and uncertain at −0.00026 [−0.00057, +0.00004].

The timeout fit included all 82,242 inferred flags and one in sixteen
other turns with inverse sampling weights, from 16,816,764 decisions.
The clock sequence begins at Black's first decision. A final time
forfeit counted when the player to move lost or drew. Disconnects and
adjudications can make this proxy imperfect. In October v6 forecast a
0.495% rate against 0.483% observed, compared with 0.547% for v5.
V5 had a slightly better Brier score, 0.00361 versus 0.00365.
V6 forecast 3.63% draws against 3.55% observed on played positions.
Three-outcome loss fell from 0.67830 to 0.66906.

## Predicting the next mistake

The [Maia paper](https://arxiv.org/abs/2006.01855) treats choosing a
move and predicting a large mistake as separate tasks. I tested how
much of the move-choice signal Swindlefish could use in a browser.
The mistake predictor answers one question. Given the position and
clocks, how likely is the mover to play something that drops more than
five points on a 100-point engine scale?

The label comes from two fresh, single-line NNUE searches at depth 10,
one before the move and one after. I reversed the second evaluation to
keep the mover's perspective. The scale is
`100 × sigmoid(0.00368208 × clamp(cp, −1000, 1000))`. The label is
sensitive to depth. At depth 12, 8.6% of the 800 October labels changed.
A five-point loss on this scale can differ from five points of
Swindlefish's rating- and clock-dependent score. Both grades and the
bar keep their own definitions.

One non-forced decision per game supplied 15,360 training examples.
The full September calibration set had 2,560 decisions at depth 7 and
480 of those at depth 12. The full October test had 3,200 decisions at
depth 7 and 800 of those at depth 12. A hash selected a ply before
looking at the played move. If the position had only one legal move,
I skipped that game. I also checked the first sampled decision and a
randomly selected decision in the same Chess.com games. The first
sample leaned heavily toward the opening. The mixed sample is the
better transfer check.

The compact model gives a weight to each of up to 20 candidate moves.
Training targets mix 75% of Maia's probability at the nearest rating
with 25% of the observed human choice. The model uses cues such as
captures, checks, hanging pieces, move distance and the score gap.
A second set of trees uses the estimated probability of a safe move,
the expected loss and the spread of the weights, alongside ratings,
clocks and threats. Two-fold training kept each game's played move
out of the predictions used to train this second model. The browser
needs neither Maia nor a second search. The human-only comparison
used the same pipeline with no Maia weight.

### The first experiment

With NNUE candidate searches, these were the original log losses.
The count model also gets rating, clock, evaluation, legal move count
and score gaps. The board model adds geometry and tactical cues.

| Decisions | Count | Board | Human only | Compact | Full Maia features |
| --- | ---: | ---: | ---: | ---: | ---: |
| October, depth 7, 3,200 | 0.47809 | 0.47480 | 0.46759 | 0.46959 | 0.45232 |
| October, depth 12, 800 | 0.47619 | 0.47302 | 0.46196 | 0.46953 | 0.44482 |
| Chess.com mixed, depth 12, 240 | 0.50287 | 0.49254 | 0.47434 | 0.46760 | 0.46083 |

The compact model beat the count model on the larger sample by 0.00850
[0.00206, 0.01494]. It did not show a clear advantage over learning from
human moves alone. Full Maia still had the best loss. On the 3,200
decisions, 95.4% of played moves were in the search. The compact policy
picked the played move first 40.8% of the time, compared with 46.2% for
Maia and 34.4% for Stockfish.

### What the browser actually runs

The bundled single-threaded Stockfish 16 worker reported classical
evaluation. Native Stockfish 16 enabled NNUE by default. On the same
800 positions at depth 12 with 20 lines, the two picked the same top
move 482 times. Changing only the candidate search shifted the first
compact model's risk by 8.8 percentage points on average in absolute
terms. It moved by over ten points on 272 decisions. Loss rose from
0.46953 to 0.50978, a change of +0.04025 [+0.01684, +0.06367].

I reran native Stockfish with NNUE switched off. All 48 independent
spot checks then matched the WebAssembly output down to the ordering
and centipawn scores of every candidate. The app now requests classical
evaluation explicitly and uses a matching cache key. This test ran
the npm WebAssembly binary under Node. Threaded browser searches may
differ. The direct score comparison uses one line per state. Interactive
review can combine 20 lines for the reviewed player, one for the
opponent and existing PGN evaluations while searches finish.

### Final app candidate

On the same 6,383 October decisions, native depth-12 **classical**
single-line searches gave v4 a loss of 0.59521, v5 0.58596 and v6
0.58336. The v6 change from v4 was −0.01185 [−0.02373, +0.00003].
Its largest calibration gap was 4.17 points. Switching from NNUE to
classical hurt v6 by 0.00774 [0.00215, 0.01333]. The score model still
trains on NNUE evaluations. A full refit on classical evaluations
remains a useful comparison.

I retrained the mistake model on classical candidates from the same
15,360 positions and recalibrated it on 480 depth-12 September searches.
The label still uses separate NNUE searches. The score and mistake
models have independent weights. I kept the original recipe for mixing
Maia and human choices. This follow-up used the same October positions
that exposed the mismatch, so the results are exploratory.

| Depth-12 candidate inputs | Decisions | Count | Board | Human only | Final compact | Original compact |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| October, browser WASM under Node | 800 | 0.49105 | 0.48195 | 0.47766 | 0.47763 | 0.50978 |
| Chess.com mixed, native classical | 240 | 0.49690 | 0.50564 | 0.50438 | 0.48776 | 0.47044 |

On October the matched fit reduced the loss by 0.03215
[0.01315, 0.05115] against the original compact model. Compared with
the matched count model the change was −0.01342 [−0.02777, +0.00094].
The human-only model was effectively tied. On Chess.com the original
compact model scored better, with a wide interval. I would use the
estimates to spot difficult decisions during review and avoid treating
a particular percentage as precise.

The final model's October ROC AUC was 0.748. Predicted risk averaged
25.4% and observed risk was 24.1%. Sorted by predicted risk, the five
groups of 160 decisions had observed rates of 5.0%, 9.4%, 25.6%, 33.1%
and 47.5%. With the deeper label the overall rate fell to 22.0% and
AUC rose to 0.753. The larger difference between forecast and
observation is a reason to keep testing the definition of a mistake.

## Verification and next check

The fast PGN reader and the reference reader agreed on 31,760 moves
and 3,825 sampled rows from 480 games across all 80 windows. Eight
anonymized PGNs check the browser against Python on 64 decisions,
including the risk estimate, played score, live score, draw and timeout
probabilities. The model exports add about 447 kB combined after gzip
when the v6 build loads them. The default build loads neither model.

The November rehearsal for the frozen score model exceeded the
calibration limit. December is untouched. Use the
[reproduction guide](v6-reproduction.md) for the frozen check.
It reuses the v5 monthly games, then optionally scores mistake risk
with the actual single-threaded WASM engine. The older v5 freeze
remains separate.
