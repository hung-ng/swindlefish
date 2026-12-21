# What to try after v6.1

Keep the [December evaluation](grading-december.md) unchanged. Two improvements deserve another test on games that played no part in choosing them. Use Maia-3 with recent board history to predict a player's next move. For expected points, test a small adjustment in no-increment games when either clock drops below ten seconds.

The app and its frozen model files are unchanged. These studies ask different questions, often on overlapping samples. A better prediction of the next move does not by itself establish that the app can grade the move better.

## Nine experiments

| Question | Finding | Decision |
| --- | --- | --- |
| [Which move will a player choose?](next-policy.md) | On 23,212 decisions Maia-3 matched 52.96% of first choices, up from 47.15% for the original Maia. The gain survived a player-disjoint comparison. | Measure browser speed, memory and load time in a private trial. The study ran the newer networks on CPU. |
| [How much do the last seconds matter?](next-clocks.md) | On 9,538 fresh played turns under three seconds without increment, average overprediction fell from 1.07 to 0.18 percentage points. The timeout adjustment overpredicted flags. | Retest the score rule alone. Leave the timeout calculation unchanged. |
| [Which endgames are hard for humans?](next-endgame.md) | Players missed an only winning move 24.4% of the time. With five or more wins the rate was 2.8%. The final score benefit over v6.1 was uncertain. | Use the number and type of winning moves to explain difficulty. |
| [Can we predict tempting mistakes?](next-decisions.md) | Players chose a tempting error on 8.69% of matched turns and another similarly costly error on 0.73%. A fitted warning benefited from knowing how much move probability Stockfish left off the list. | Test a recalibrated warning on new games. Keep the existing warning until then. |
| [Where should the engine spend more time?](next-adaptive.md) | At roughly equal nodes, uniform search beat the cold adaptive rule. Reusing the first search helped the adaptive version without establishing a win over uniform. | Keep uniform search. The experiment used one line per board. |
| [Do extra human replies improve expected points?](next-outcomes.md) | Two Maia-3 moves improved on several fitted controls. Unchanged v6.1 still had the lowest point estimate on 1,200 November games. | Skip the extra searches in the app. |
| [Does an explicit board representation help?](next-outcomes.md) | The small board network lost to v6.1. Neither blend showed a clear gain. Adding five seconds sometimes reduced the neural forecast. | Keep the current score model. |
| [Do the results transfer to Chess.com?](next-chesscom.md) | On 4,341 games v6.1 reduced log loss by 0.00918 against v4. A new calibration helped there, with an inconclusive result on 480 separate games. | Keep the corrected benchmark. Test the refit on more players. |
| [Can prior games improve a forecast?](next-chesscom.md) | Profiles showed no clear gain over recalibration or shuffled profiles. Only 563 games had style history for both players. | Keep review independent of personal archives. |

## What counts as evidence

We separated the [original questions](next-protocol.md) from [follow-ups chosen after seeing results](next-followup.md). Most November games had already appeared in an earlier study. The second clock sample used 16,000 different games from that same month. The separate search pilot also checked its games against earlier samples. The reported intervals are conditional on the fitted models and do not correct for all the comparisons we tried.

The [research notes](next-references.md) link to external results and implementations. The [reproduction guide](next-reproduction.md) lists the exact inputs, scoring conventions and offline tests.
