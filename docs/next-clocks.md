# What changes under three seconds?

Keep the existing timeout model. Test a narrow change to expected points when there is no increment. A mover with two seconds and an opponent with twenty should get a slightly lower forecast than v6.1 gives today.

## First pass

We fit two adjustments in September. One changes the chance of scoring after making a move. The other changes the chance of running out of time before moving. Both use the original log odds as a fixed starting point, penalize additional coefficients and give each game equal total weight within the fitting sample. See the [study plan](next-protocol.md), [code](../research/scripts/next_time.py) and [first results](next-time.json).

The score fit used 255,047 played turns. It included a single legal reply, check with a choice, the fraction of the last ten seconds spent by each player and interactions with increment and move difficulty. The timeout fit used 28,601 turns under three seconds, including unplayed final flags. It added a zero reading and increment to the difficulty indicators. We kept the [three-second risk floor](v62-clock.md). For both fits, the earlier clocks are the last readings before the decision.

The general November comparison covered 12,721 turns in 1,600 games. The change in score log loss per game was −0.000057 with a 95% interval of −0.000252 to +0.000138. Only 94 decisions had a single legal reply. Neither those nor the 678 checks with a choice gave clear evidence for the adjustment.

The separate 24,000-game clock panel yielded 15,676 played turns under three seconds. On the 14,074 without increment, loss per turn fell by 0.003005. The interval was −0.004148 to −0.001861. For the 1,602 with increment, the interval ran from −0.002233 to +0.001024. The fit could even penalize gaining time with increment because the interaction reversed the own-clock slope. We dropped those terms from the follow-up.

## A second sample

We [specified the follow-up](next-followup.md) and took eight more November windows with 2,000 games each. We checked the games against 36,000 earlier November IDs. The same Stockfish 16 classical depth-12 setup scored the current position and up to two earlier positions for v6.1. No weights changed during this test.

Let `spent(t) = clip(1 − t / 10, 0, 1)` for clock readings in seconds. In no-increment games, add `−0.18224 × spent(own) + 0.15182 × spent(opponent)` to the original log odds before applying the usual material limits. These are the two September coefficients rounded for display. At two seconds versus twenty, a 50% forecast becomes about 46.4%. Above ten seconds on both clocks, the adjustment is zero.

| Fresh sample | Turns | Original loss | Adjusted loss | Paired 95% interval for change |
| --- | ---: | ---: | ---: | ---: |
| Played, mover under 3 s, no increment | 9,538 | 0.380409 | 0.378738 | −0.002835 to −0.000506 |
| Including unplayed flags in the same conditions | 12,541 | 0.319559 | 0.318536 | −0.001858 to −0.000188 |
| One played turn per game from the general sample | 2,000 | 0.563711 | 0.563633 | −0.000243 to +0.000087 |

The primary comparison weights turns equally and clusters uncertainty by game. It included 2,441 games. Average overprediction fell from 1.07 to 0.18 percentage points. Seven of eight windows favored the adjustment. Giving each contributing game one vote also favored it, by 0.004508 in log loss. For the live forecast we held timeout risk fixed and credited a draw on a flag when the opponent lacked mating material. The general sample is too small to establish a gain across ordinary play. See the [full results](next-fresh.json).

The primary games involved 4,602 accounts. Only 259 appeared more than once, with at most four games each. Allowing for correlated errors across both players gave almost the same per-turn interval, −0.002841 to −0.000501. The app uses the declared base before Black's first move. Excluding those turns removed 170 zero-base starts from the increment group. The wider fit still showed no clear benefit for that group. The no-increment result was unchanged.

We then [checked other turns affected by the same rule](next-clock-scope.json), sampling one played turn per eligible game in each group. When the mover had at least three seconds and the opponent had less, loss fell by 0.00195 across 3,270 games, with an interval for the change of −0.00250 to −0.00140. With both clocks at three or more and at least one under ten, loss fell by 0.00144 across 4,353 games, with an interval of −0.00192 to −0.00096. These groups reuse games from the follow-up.

The sampler excluded reduced starts marked in the PGN headers. That missed some tournament games. In 237 games without increment, at least one of the first two clock readings was half the base time rounded up despite the absence of a Berserk flag. Removing those games left 9,156 primary turns. The change in log loss was −0.00164 [−0.00281, −0.00047] with the same coefficients. This check cannot identify every reduced start.

## Why timeout weights matter

A game can contribute many successful moves under three seconds but only one final flag. If a player flags on the first such turn, that one observation receives the full game weight. If they survive ten turns and then flag, the final flag receives only one eleventh. That changes the quantity being estimated.

In the first November panel the game-weighted adjustment reduced loss per game by 0.03639 but increased loss per turn by 0.02325. It overestimated flag frequency by 7.89 percentage points across turns. In the new sample it overestimated by 8.08 points across 14,054 turns. The existing model missed by 0.48 points. Fitting the adjustment per turn brought the miss to 0.39 points but left a loss change of +0.000058, with an interval of −0.000065 to +0.000181. Keep the [v6.2 specialist](v62-clock.md) for this comparison.

All results use November 2026 Lichess games. Repeated players and the shared time period limit what these intervals tell us about another month. The [December comparison](grading-december.md) still uses its original models.
