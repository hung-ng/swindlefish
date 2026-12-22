# Can we predict costly moves?

A better move predictor can tell a reviewer which mistake deserves a closer look. The probability of making a mistake is a separate question. These experiments use a Stockfish evaluation mapped to [engine points](../research/swindlefish/winprob/mistake.py) on a 0 to 100 scale. A loss of 15 such points does not imply a 15 percentage point fall in a player's expected tournament score.

## When a tempting mistake gets played

On the 2,000 [grading games](grading.md) we reviewed 64,987 non-forced decisions after the first ply on the assigned side. We took the first of the trial Maia policy's top three candidates that cost at least 15 engine points against Stockfish's best move. This selected 11,222 opportunities. Players chose that move 1,039 times, or 9.26%. When it ranked first they chose it 26.5% of the time.

On 9,368 boards we could pair it with a move outside the top three that also cost at least 15 points. We took the closest cost within five points. Players chose the tempting move 814 times and the comparison move 68 times. The paired difference was 7.96 percentage points, with a game-clustered 95% interval of 7.34 to 8.59. The moves can differ in other ways. The comparison measures how well Maia ranked the options. It does not tell us whether choosing an earlier move to set a trap would improve anyone's score.

A second search checked the cases players actually chose. Stockfish 16 NNUE at depth 10, one line and a fresh 16 MB hash, confirmed the 15-point drop for 729 of 1,039. Of those, 721 had a recorded reply. In 406 cases the reply preserved the advantage within five points, or 56.3% with an interval of 52.7% to 59.9%. Without that second check the original classical depth-12 searches gave 624 of 1,024. The two estimates have different denominators. A game ending without a reply contributes to neither conversion rate.

[Selection and reply code](../research/scripts/followups/next_traps.py) · [Counts and intervals](next-traps.json)

## What Maia-3 adds

We used the [move study](next-policy.md) subset of 23,212 turns. This [follow-up](next-followup.md) summed the probability of every listed move that lost at least 15 points. An unlisted move cannot trigger that event. We left unlisted probability outside the sum. The event occurred 778 times. Each model also nominated its most likely costly move on every board with one. We counted a hit only if that exact move was played.

| Model | Predicted frequency | Brier score | Hits out of 778 |
| --- | ---: | ---: | ---: |
| Original Maia | 4.98% | 0.02779 | 455 |
| Maia-3 with history | 3.50% | 0.02216 | 504 |
| Maia-3 with history and clocks | 3.66% | 0.02201 | 502 |

The observed frequency was 3.44% after weighting games equally. The Brier score averages squared probability errors within games and then across games. Maia-3 reduced it by 0.00563, with a 95% interval of 0.00482 to 0.00644. The direction held on the 3,375 turns where every legal move was searched, with the stricter requirement that the score after the actual move also confirm the loss, and with a five-point cutoff. The counts of exact hits are unweighted.

[Event definitions](../research/scripts/next_mistakes.py) · [All comparisons](next-mistakes.json)

## An independent check of warnings

We then chose up to four decisions per game by hash, 7,963 across 1,998 games. We used a separate evaluator before and after the move, Stockfish 16 NNUE depth 10 with a fresh 2 MB hash. The target here is a drop of **more than five** points on that search. It includes moves that Stockfish's original candidate search missed. There were 1,990 mistakes, including 288 on the 341 unlisted moves.

| Forecast | Mean risk | Brier score |
| --- | ---: | ---: |
| Fitted warning in the private trial | 24.49% | 0.16150 |
| Original Maia, raw probability on listed mistakes | 16.27% | 0.19579 |
| Maia-3, raw | 13.41% | 0.19023 |
| Maia-3 with clocks, raw | 13.79% | 0.18873 |
| Equal blend of the trial and Maia-3 with clocks | 19.14% | 0.16438 |

The observed rate was 25.00% with equal game weights. The clock-aware blend made Brier score worse by 0.00288, with a 95% interval of +0.00079 to +0.00498. The raw estimates miss unlisted moves and disagreements between the original evaluation and the second search. The trial's warning model already learned from earlier NNUE labels. Keep the fitted warning for now. The next check tests whether learning how much weight to give Maia-3 changes that conclusion.

[Independent judge](../research/scripts/next_judge.py) · [Results including omitted probability](next-judge.json)

## Can the fitted warning use Maia-3?

After seeing the aggregate above we [split the same games by time window](next-followup.md). We fit a logistic regression on the first four windows and scored 3,982 turns in the final four. Each half contained 999 games. All fits started with the log odds of the trial warning and an intercept. The extra inputs were the square root of the total probability beyond the candidate list and the square root of the probability of a listed mistake. We gave each game equal weight.

| Fitted inputs | Brier score |
| --- | ---: |
| Recalibrated trial warning | 0.16098 |
| Plus both probabilities from original Maia | 0.16018 |
| Plus only omitted probability from Maia-3 | 0.15861 |
| Plus both probabilities from Maia-3 | 0.15750 |
| Plus both from clock-aware Maia-3 | 0.15743 |

With both Maia-3 inputs, Brier score fell by 0.00348 versus recalibration alone. The paired interval for the change was −0.00487 to −0.00209. The amount of probability outside Stockfish's list accounted for much of the improvement. The extra clock adjustment changed little. We chose this comparison after seeing the aggregate results, so the next test needs different games. This result supports testing a refitted warning separately from the existing trial.

[Calibration code](../research/scripts/next_warning.py) · [Weights and intervals](next-warning.json)
