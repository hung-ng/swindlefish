# October checks for the private build

Keep the smaller Maia-3 model in private testing. It predicted the next move more often and gave better mistake warnings than the original trial. The clock comparison was less decisive. The stronger correction had lower average error, but the interval includes no improvement over the previous rule.

## Plan

Use the retained October 2026 v6 windows. In each window skip the first 2,000 records and take the next 2,000 eligible games. Require the expected month, unique game IDs, a positive base time and both initial clock readings equal to that base. Check these games against the earlier October decision and score samples. The ending study has already examined these windows. October precedes the November fits, so this tests sensitivity to a different month. Keep all networks, warning coefficients and clock rules fixed. Leave December grading untouched.

* On the first 250 selected games per window use the [candidate sampling rule and judge](candidate-protocol.md) for up to two played decisions per game. Compare the original trial, full Maia-3 and dynamic eight-bit Maia-3. Measure accuracy, Brier score and mean warning bias with equal game weights. Report calibration by risk band, time control and rating. Include a sensitivity check with no repeated players.
* Across all selected games compare the previous private rule and shared refit against v6.1 on played turns under three seconds without increment. Use the same turn weighting and paired game intervals as the [November test](extension.md). Check ratings below 1500 in games shorter than three minutes separately. Include live forecasts with flags.
* Use paired 95% intervals without a correction for multiple comparisons. Treat these findings as exploratory. Do not select new coefficients on this sample.

## Human moves and mistake warnings

The 2,000 games supplied 3,999 decisions. The observed mistake rate was 24.65%, using a loss of more than five engine points as judged by a separate depth-10 NNUE search. Lower Brier scores mean smaller squared probability errors.

| Model | Played move first | Mean warning | Warning Brier |
| --- | ---: | ---: | ---: |
| Original Maia trial | 46.88% | 24.30% | 0.16113 |
| Full Maia-3 | 52.80% | 25.18% | 0.15695 |
| Dynamic eight-bit Maia-3 | 53.00% | 25.18% | 0.15693 |

The eight-bit model gained 6.13 percentage points [4.83, 7.42] over the trial and reduced Brier by 0.00420 [0.00278, 0.00563]. Keeping at most one appearance per player left 1,963 games. The gains were 6.09 percentage points and 0.00435. The comparison gives little reason to prefer one Maia-3 format on accuracy alone.

The smaller model overpredicted mistakes by 0.53 percentage points [−0.73, +1.79]. The estimated bias was +2.46 points with increment and −0.11 without. Both intervals include zero. A single downward shift based on the [December arenas](extension.md) could make predictions worse for other players.

| Predicted risk band | Turns | Mean warning | Observed rate |
| --- | ---: | ---: | ---: |
| Below 10% | 731 | 6.42% | 4.71% |
| 10% to below 20% | 1,274 | 14.61% | 15.88% |
| 20% to below 30% | 753 | 24.46% | 25.18% |
| 30% to below 40% | 440 | 34.98% | 32.41% |
| 40% and up | 801 | 54.28% | 52.65% |

Each game has equal weight within each band it contributes to. The [aggregate results](october-check.json) also show bias by rating and starting time. The risk band keys give the inclusive lower bound in percent.

## Time pressure

The primary sample included 9,327 played turns in 2,444 games. The table shows changes in log loss. Negative values favor the shared refit.

| Shared rule minus previous private rule | Turns | Change and 95% interval |
| --- | ---: | ---: |
| Mover under three seconds | 9,327 | −0.000715 [−0.001694, +0.000264] |
| Same, rating below 1500 and start under three minutes | 963 | −0.000632 [−0.002514, +0.001250] |
| Including final flags | 12,372 | −0.000572 [−0.001290, +0.000146] |

Against unchanged v6.1, the previous rule changed primary loss by −0.00148 [−0.00279, −0.00017]. The shared refit changed it by −0.00219 [−0.00443, +0.00005]. For lower-rated players in short games, the shared rule's change versus v6.1 was −0.00229 [−0.00702, +0.00245]. The possible regression seen in November did not repeat, but a small loss is still plausible.

## Checking the November starts

Some tournament games showed shortened starting times without a Berserk header. As an extra check, we applied the October clock filter to the three earlier November samples. We retained the original coefficients and drew no replacement games. The published tables for those studies still use their original rosters.

| November comparison after filtering | Played turns | Change in log loss |
| --- | ---: | ---: |
| [Earlier sample](next-clocks.md), previous rule minus v6.1 | 9,153 | −0.001635 |
| [Candidate](candidate.md), previous rule minus v6.1 | 6,811 | −0.001792 |
| [Shared refit](extension.md) minus previous rule | 8,728 | −0.001539 |

Only 1,566 of the 1,600 candidate games used for move prediction remained. Maia-3 still increased first-choice accuracy by 5.81 percentage points and reduced Brier by 0.00496. Filtering the test cases cannot remove the effect of reduced starts in the original fitting data.

## Reproduction

Use the [private build environment](extension-reproduction.md) and the [v6 October windows](v6-reproduction.md), including the 500-game score rosters and 400-game decision files per window. Run the [check](../research/scripts/october_check.py) from the root with the original candidate files, November panels and compressed model available.

```sh
.venv/bin/python research/scripts/october_check.py
.venv/bin/python -m pytest -ra research/tests/test_october_check.py
```

Each three-number array gives the estimate and the lower and upper limits of its paired 95% interval. Warning bias is predicted minus observed. The script verifies retained searches before reuse and rebuilds the clock panel. It writes only aggregate results to the repository.
