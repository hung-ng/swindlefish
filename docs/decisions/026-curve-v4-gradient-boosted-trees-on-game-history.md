# 026 — Curve v4: gradient-boosted trees on the game so far

**Date:** 2026-12-13
**Status:** proposed
**Follows:** [ADR 025](025-curves-fit-on-the-stockfish-16-eval-scale.md), whose
Stockfish 16 window (2025-11 to 2026-07) is the only Lichess data used here.

## Context

Curve v3.4 is a guarded logistic model with 21 terms that each read only the
current position: eval, ratings, clocks and time control. Everything the game had
shown before that move was invisible to it, including how fast each player had been
moving, how the eval had swung, and how much material was left. The question was
how much of the outcome that history explains, and whether a model that reads it
can still keep v3.4's guarantee that the score never falls as the eval rises.

## What was built

**Whole-game rows.** `research/scripts/extract_games.py` stores each Lichess game
with evals and clocks as per-ply arrays: eval and clock after each move, and
material, legal-move count and check before each move. Lichess months 2025-11 to
2026-07 were cut into disjoint windows by phase: 0.5 and 0.125 for fitting, 0.375
for validation, and 0.625 read once as the test set. Each window holds about
94,000 games a month.

**History features.** `research/swindlefish/winprob/history.py` builds a row for a
sampled ply from moves `0..i-1` only. A test changes every value at or after ply
`i` and checks that row `i` stays the same. There are 41 inputs, in five groups:

| Group | Inputs |
|---|---|
| Current position | eval, mate sign, both ratings, both clocks, base time, increment, v3.4's guarded logit |
| Pace | ply, mover's last, recent and mean time spent, opponent's last and recent time spent, mover's clock drain |
| Eval history | eval 1, 2, 4 and 8 plies ago, highest and lowest eval over the last 10 plies, their spread and largest drop |
| Board | piece counts for both sides, legal moves for both sides, in check, plies since the last capture |
| Fast moves | moves under one second in each player's last five, mover's share of the total clock |

**Model.** scikit-learn's `HistGradientBoostingClassifier`: 255 leaves per tree, at
least 1,500 rows per leaf, learning rate 0.08, early stopping on a 5% game-hash
slice of the fitting rows. It stopped at 835 trees. The eval and v3.4's logit are
constrained monotone increasing. v3.4's logit never falls as the eval rises, so v4
cannot either. Draws enter as two half-weight rows. The fit used 9.93 million rows
from 1.65 million games, six plies per game.

## What was measured

**One-shot test,** phase 0.625: 6,739,868 rows from 842,638 games, none read before.
Confidence interval from a game-cluster bootstrap.

| Curve | Log-loss | vs v3.4 (95% CI) | Worst decile | Winning scramble | Scramble (G4) |
|---|---|---|---|---|---|
| v2, aligned refit | 0.57949 | +0.00608 | 1.94pp | +5.68pp | −13.26pp |
| v3.4 | 0.57341 | | 1.90pp | +2.95pp | −0.88pp |
| v4 | 0.55555 | −0.01786 [−0.01809, −0.01761] | 0.21pp | +0.37pp | −0.29pp |

v3.4 gained 0.006 over v2. v4 gains 0.018 over v3.4, three times as much, and its
worst calibration decile falls from 1.9pp to 0.2pp. The winning-scramble error,
which no logistic round got under 2.75pp, is 0.37pp.

**Where the gain comes from.** Each group added on top of the current-position
inputs, scored on validation (v3.4: 0.57313):

| Inputs | Log-loss |
|---|---|
| Current position only, as trees | 0.56249 |
| + pace | 0.55937 |
| + eval history | 0.56060 |
| + board | 0.55896 |
| Everything, with titles and mate distance | 0.55543 |
| The 41 the app can supply | 0.55622 |

About 0.011 of the gain comes from trees alone, on the inputs v3.4 already had,
which shows the logistic form was too stiff. The rest comes from history, with pace
and board counting most. Titles and mate distance are worth 0.0008 together. The
app does not have them (chess.com PGNs carry no titles, and the app collapses mates
to ±10000), so they were left out.

**Size.** 835 trees, 7.0 MB of JSON, 2.43 MB gzipped. A 274-tree model with a higher
learning rate is 0.0017 worse. The app already downloads a 40 MB network, so the
full model ships, loaded lazily in its own chunk.

## chess.com

The app reviews chess.com games with a curve fitted only on Lichess. To check it,
`collect_chesscom.py` sampled 17,898 rated bullet, blitz and rapid games from
October and November 2026, and `score_chesscom.py` scored every position with
Stockfish 16 at depth 12, the app's settings. `collect_chesscom.py split` assigns
each username to a fitting or a judging half. A game counts only when both
players fall in the same half, so no player is seen in a fit and then judged.

**chess.com publishes post-game ratings.** A PGN's `WhiteElo` and `BlackElo` are
each player's rating after the game, not before it as on Lichess. Across 49,290
pairs of one player's games, the rating change between two games follows the later
game's result 69% of the time and the earlier game's 50.5% of the time. The
change is a median of 8 points and reaches 80 at low ratings. A curve that reads
these ratings is partly reading the result.

This decided the first attempt at a fix. A v4 variant trained with a chess.com
flag and chess.com rows at weight 10 scored 0.524 on the judging players, against
0.553 for plain v4. It was reading the leak. Given pre-game ratings it scored
0.572, worse than plain v4, and its worst decile was 5.4pp. It was dropped.

`collect_chesscom.py pregame` recovers each player's pre-game rating from the
previous rated game in the same time class in their archive. On the 4,341 judging
games where both were found:

| Curve | Post-game ratings | Pre-game ratings | Worst decile |
|---|---|---|---|
| v2, aligned refit | 0.57777 | 0.58057 | 1.78pp |
| v3.4 | 0.56957 | 0.57319 | 2.26pp |
| v4 | 0.55368 | 0.56495 | 2.66pp |

v4 beats v3.4 by 0.008 on chess.com, under half its Lichess gain, and stays inside
the 3pp bar. Residuals by rating band and by time class are all within 0.8pp. The
saturated non-mate region misses its 1pp bar (−1.75pp; v3.4 −2.94pp).

A rating map, `a + b * rating` for both players and fitted on the fitting
players' games, gains v4 only 0.0003 on the judging players once ratings are
pre-game. The fitted map moves a 1500 rating by under 20 points. chess.com needs
no adjustment beyond honest ratings.

**Eval source.** Lichess's `%eval` comes from deeper server searches than the app's
depth 12. 4,050 test-phase Lichess games were re-scored at depth 12
(`rescore_games.py`) and scored both ways on the same plies
(`eval_source_check.py`). Depth-12 evals cost v4 0.0018 (0.55946 to 0.56130) and
v3.4 0.0017. That is a real cost, but small, and it rules out eval source as the
reason the chess.com flag looked so strong.

Teaching the model the eval source did not recover it. 40,500 fitting-phase games
were re-scored at depth 12 and added at weight 5, with a flag the app would set
to 1. On the depth-12 test rows the flagged model scored 0.56233, worse than plain
v4's 0.56130. The gap looks like search noise, which no input describes.

## Decision

Curve v4 is the gradient-boosted model above, behind `VITE_SWINDLEFISH_CURVE=v4`.
The default stays v2 until the December 2026 off-corpus check.

In the app (`app/src/model/featuresV4.ts`, `trees.ts`, `winprob.ts`):

- `historyFeatures` rebuilds the 41 inputs from the parsed game. Twenty-four
  validation games, rebuilt as PGN text, must match Python to 1e-9 on every input
  and on the final logit (`winprobV4.test.ts`).
- Positions without a game like the fitting ones behind them fall back to v3.4:
  ply 0, lines entered in scratch analysis, and games without a `%clk` tag on
  every move or without a parseable TimeControl. Untagged clocks would otherwise
  read as no time spent on any move.
- The history uses the TimeControl header's increment, as the fit did, even for a
  berserked Lichess side, where the rest of the app uses zero.
- A forced mate never scores below the non-mate eval at the +1000 clamp on the
  same history, and being mated never scores above the −1000 one
  (`trees.py:guard_mate`, `winprob.ts:logitV4`). `mate_sign` has no monotone
  constraint, and a code review found the raw trees scoring a mate below +1500 on
  most histories in the goldens. On validation the guard changes 70,856 of 335,361
  mate rows, by up to 0.26, and moves log-loss from 0.55533 to 0.55536. The
  goldens and `fit_v4.py` scoring apply it, so the December check measures the
  model as it ships. The test numbers above are from before the guard.
- Grading swaps only the eval-dependent inputs and holds the history.
- Clock counterfactuals (the clock tax) move the history's clock and clock share
  with the input's clock, through `withStmClock`.

For chess.com games, every curve reads pre-game ratings (`app/src/chesscom/api.ts`).
The reviewing player's comes from their previous rated game in the same time class
in the archives already downloaded. The opponent's is their post-game rating
moved back by the reviewing player's change. Against exact pre-game ratings that
estimate is off by a median of 0 points and by 8 at the 90th percentile, and it
scores the same (0.56487 against 0.56495). A game with no earlier one in the
fetched archives keeps its published ratings.

## Alternatives considered

- **LightGBM.** Not installed. scikit-learn's histogram trees are the same family.
- **A smaller model.** Rejected. It costs 0.0017 for a download the app can afford.
- **Mate distance and titles.** Rejected for now. They are worth 0.0008 together
  and need new plumbing in the app.
- **A chess.com flag in the model.** Rejected. Its gain was the post-game rating
  leak (above).
- **A chess.com rating map.** Rejected. It is worth 0.0003 once ratings are
  pre-game.
- **An eval-source flag fitted on depth-12 re-scores.** Rejected. It scored
  0.001 worse on depth-12 evals than the model without it.

## Consequences

- The December 2026 off-corpus check (G8, G9) now covers v4 as well as v3.4. It
  needs whole games, re-scored with Stockfish 16, not single positions.
- Any change to how the app parses clocks, evals or material must keep the
  goldens passing. A silent mismatch would feed the trees inputs they never saw.
- A newer engine in the app means refitting, as ADR 025 already requires.
- Before this change, every chess.com review under every curve read post-game
  ratings, so each position's score leaned slightly towards the actual result. The
  pre-game fix applies to v2 and v3.4 as well as v4.
- Any future chess.com data must use pre-game ratings. Fitting on published ones
  would teach a model the result.
