# Can the practical score anticipate a missed defense?

**Keep the earlier opening correction and the length-weighted fit
for a separate test on another month.** The earlier correction had the
lowest estimated total loss of the two. The length-weighted fit helped
short games and still beat unadjusted v6.1 in longer games. The planned
combination of all three changes failed the test.

The [November selection](opening-selection.json) records the two fits
to compare against v6.1 on fresh 3+0 games. Keep both fixed. Report
summed loss and mean within-game loss, including short games separately.
This comparison is independent of the [December grading test](grading-december.md).

## The trade-off in short games

The first column sums natural log loss across each game and reports
the change per 1,000 games. The other columns average loss within
each game first, so a six-position game counts as much as a long one.
Those changes are in millionths. Negative favors the named method.
Draws count as half a win. Brackets give approximate 95% intervals.

| Compared with v6.1 | Total per 1,000 games | Under 40 live positions | 40 or more |
|---|---:|---:|---:|
| Earlier correction | −2.54 [−3.60, −1.48] | +133 [+43, +222] | −40 [−59, −22] |
| Length-weighted fit | −1.59 [−2.46, −0.72] | −120 [−194, −47] | −19 [−33, −5] |
| All three changes | −2.63 [−3.97, −1.29] | +242 [+134, +350] | −46 [−69, −22] |

For the length-weighted fit, each training position gets a weight
proportional to one divided by the game's number of live positions.
The live forecast never uses the final length. Relative to the earlier
correction, this fit reduced mean within-game loss by 253 millionths
in 28,478 short games and increased it by 21 in 133,558 longer games.
Across all games it saved 27 millionths [3, 50] when each game counted
equally. Its estimated cost in total loss was +0.95 per 1,000 games
[−0.08, +1.97]. The direct comparison with v6.1 was exploratory.

The change in White's score helps explain the trade-off. These averages
give each supported opening position one vote. We split the games by
length after making the predictions.

| White's score out of 100 | v6.1 | Earlier correction | Adaptive | Length-weighted | Actual |
|---|---:|---:|---:|---:|---:|
| Short games | 52.92 | 52.39 | 52.15 | 53.00 | 53.96 |
| Longer games | 52.90 | 52.37 | 52.13 | 52.91 | 51.52 |

Ordinary adaptive training lowered White's score in both groups.
Weighting by length moved it back up in both. In the 3,555 games with
fewer than 16 live positions, the length-weighted change against
v6.1 was still uncertain at −113 millionths [−302, +77].

## The three changes against the earlier correction

| Change | Total loss per 1,000 games | Short games, millionths | Amplified updates |
|---|---:|---:|---:|
| Tactical risk | −0.04 [−0.14, +0.07] | −4 [−17, +10] | 0 |
| Adaptive calibration | −0.08 [−0.68, +0.51] | +116 [+64, +167] | 0 |
| Adaptive with length weights | +0.95 [−0.08, +1.97] | −253 [−352, −154] | 0 |
| Tactical and adaptive | −0.09 [−0.69, +0.50] | +115 [+62, +167] | 0 |
| Immediate return at mate in one | −0.001 [−0.006, +0.004] | −4 [−6, −3] | 97 |
| Tactical, adaptive and immediate return | −0.09 [−0.69, +0.50] | +109 [+57, +161] | 116 |

The combined model saved an estimated 0.11 per 1,000 games in the
opening and gave back 0.02 after departure. Its total improved in 16
of 32 windows. The unweighted check gave +0.14 [−1.07, +1.35].
Squared error per live position changed by −0.61 millionths
[−4.77, +3.55]. The estimated overall gain was uncertain, short
games got worse and the immediate return broke the step limit.

### Predicting the next reply

The opening line helped predict both kinds of error. Defender rating
added information about costly moves. For moves allowing mate, the
sample was too small to establish a gain from rating beyond the line.

| Error | Errors / eligible turns | Pooled log loss | By line | By line and rating |
|---|---:|---:|---:|---:|
| Allow mate in one | 36 / 8,530 | 0.02733 | 0.01711 | 0.01748 |
| Lose at least 100 centipawns | 901 / 56,187 | 0.08219 | 0.06678 | 0.06424 |

We tested mate by playing each legal defense and checking the opponent's
legal replies. For the centipawn test we used the depth-12 classical
Stockfish 16 search. When the last of the top 20 moves trailed the
best by at least 100 centipawns, we counted omitted moves as costly too.
This is a proxy. We did not search each omitted move separately.

The tactical fit helped in the 1,024 short games that ended with
a queen mate on f7 or f2, by 130 millionths [17, 244]. The ending
is only known in hindsight. Across the 8,001 games where a supported
position allowed a defense that could concede mate, the change was
−21 millionths [−50, +8]. The reply signal alone gave little reason
to change the outcome forecast.

### Returning to v6.1 at mate in one

The continuations contained 139 positions where the next player could
give mate. That player scored 97.12 out of 100. The earlier correction
predicted 96.21 and the immediate return predicted 96.83. The return
clears the correction even if the player misses the mate. It recovered
only about 3% of the earlier correction's short-game loss against v6.1.

Both immediate returns enlarged some updates by up to two points and
reversed one. Neither created a new swing over five points. These are
counts in the replays, without sampling weights. The reversal came after
`1.e4 e5 2.Nf3 d6 3.Bc4 Bg4 4.Nc3 h6 5.Nxe5 Bxd1 6.Bxf7+ Ke7`.
White has `7.Nd5#`. On Black's last move v6.1 went from 97.18 to
96.69 for White. The combined fit started at 96.46 and jumped back to
96.69. The reversal was small. Even without the step rule, the combined
model would have failed on accuracy.

### Queen threats outside the opening list

In an [exploratory check](opening-threats.json) we looked for the
first live position through half-move 12 where passing would allow
a queen mate on f7 or f2. We skipped defenders in check. A missed
defense means the same mate was available on the next live board,
whether or not the attacker played it. A final move has no next
live board. Of 3,183 threats, 2,515 fell outside the supported lines.
Those accounted for 167 of the 203 missed defenses. Both replays
agreed on all 668 overlapping forecasts.

| Defender rating | Missed defenses | Rate | Forecast for attacker | Actual score |
|---|---:|---:|---:|---:|
| Below 1400 | 126 / 1,510 | 8.3% | 53.10 | 54.97 |
| 1400 to 1799 | 67 / 1,273 | 5.3% | 52.13 | 54.24 |
| 1800 and above | 10 / 400 | 2.5% | 50.16 | 51.75 |

We estimated each rating band's risk from 1,620 earlier threats,
adding 40 observations at the pooled rate. Rating reduced reply log
loss by 0.00343 [0.00104, 0.00581] versus that pooled rate. The
practical forecast already gave the attacker a higher score against
weaker defenders. Attackers still scored 54.27 against a forecast
of 52.34, a gap of 1.93 points [0.26, 3.60].

We tested adding the predicted risk times the distance to a win.
The score and step limits allowed a change in 1,263 positions. The
mean forecast rose to 52.67. Log loss changed by −0.00032
[−0.00082, +0.00019]. Subtracting the pooled risk before applying
the bonus gave +0.00013 [−0.00026, +0.00052]. These checks cover
only the threat position. Neither establishes a gain over a whole game.

## How we tested the forecasts

We fixed the [test plan](opening-tactics-protocol.md) before scoring the
new games. The comparator was the [earlier correction](opening-games.md).
It adjusts v6.1 by at most two score points for known lines through the
sixth half-move. After that it aims for v6.1. On each move it keeps the
direction and between half and all of the original score change.

We used four earlier sets of November games to estimate reply frequencies
for 924 opening sequences. For each kind of error we counted replies
only where that error was possible. We added 20 observations at the
pooled rate to each line and 40 at the line rate to each defender
rating band. This limits the influence of rare replies.

The [complete-game](opening-games.md) and [short-game](opening-short.md)
studies supplied 245,151 eligible games. We fitted the outcome models
on their 1,034,198 supported opening positions. Each regression added a
regularized adjustment to the earlier log odds before applying the
two-point cap and the step limit. The tactical model uses the two
risks, their line averages and whether either mistake is possible.
The adaptive model uses color, ratings, rating differences, time spent,
the common opening adjustment and measures of defensive difficulty.
These include the gap between the best two moves, the number of close
alternatives, legal replies and attacks on f7 or f2. We also fitted
both sets together.

We tested on 162,036 rated human 3+0 games in 32 separate windows of
the November 2026 [Lichess archive](https://database.lichess.org/).
We checked for duplicates and overlap with earlier opening samples
and the November grading roster. All games count, including those
with no matching opening. The 11,087,420 live positions follow the
first move and exclude the final played move. No later move, clock
reading or outcome enters the live forecast.

We scored all 684,672 supported opening positions. We selected
8,529 games for follow-up, including all games with fewer than 16 live
positions, all games with mate in one on the first board outside the
list and a one-in-32 sample of the rest. Only the last group's
post-opening differences get a weight of 32. The unweighted check
uses the same hash sample across all groups, 5,085 games in total.
It overlaps the main estimate.

The search followed every variant until all forecasts agreed with
v6.1 or the game ended. We counted 28,017 positions after departure,
the last at half-move 22. Eight independent full app reviews checked
v6.1 and the earlier correction. They agreed on all 77 positions we
compared and confirmed no correction on the other 327 live positions.
The [aggregate results](opening-tactics.json) give the raw estimate,
lower bound and upper bound for each comparison. Approximate 95%
intervals use the largest standard error across games, archive
windows and shared players, accounting for rematches. Only the
combined fit with the immediate return was the primary test.
All test games come from one month.

## Reproduction

To check the retained November fits, run this from the repository root.
The check needs the original local inputs and only the Python standard
library. It reads the files without running the engine or training a model.

```sh
PYTHONPATH=research python3 research/scripts/openings/opening_tactics.py verify
```

The [verifier](../research/scripts/openings/opening_tactics.py) checks
`candidate.json` and `defense.json` under `data/openings/trajectories/`
against the [published selection](opening-selection.json). The earlier
correction uses the October parameters in `model`. The length-weighted
fit adds the `fits.equal` coefficients before applying the same score
and step limits. Independent replications can produce different checksums.

To rebuild the [study report](../research/scripts/openings/opening_tactics_report.py),
start with the [short-game study](opening-short.md#reproduction) and
its prerequisites. The new sample reads about 480 MB. Run the searches
in order because they share the board cache and the replay input.

```sh
. .venv/bin/activate
export PYTHONPATH=research:research/scripts
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 POLARS_MAX_THREADS=3
python research/scripts/openings/opening_defense.py
python research/scripts/openings/opening_sample.py tactics
python research/scripts/openings/opening_tactics.py search --workers 7
python research/scripts/openings/opening_tactics.py score
python research/scripts/openings/opening_threats.py --workers 7
python -m pytest research/tests/test_open*.py
```

The fitted parameters, game records and searches stay under `data/`.
The scripts leave the public app, move grades and December test unchanged.
