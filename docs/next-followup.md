# A second November check for the clock adjustment

The first [clock study](next-time.json) suggested a gain under three seconds without increment. The timeout fit improved the average across games but overpredicted flags across turns. We chose the following test after seeing those results and before collecting the new games.

Take the first 2,000 eligible games in each of eight new November Lichess windows at phase 0.41653, in the [v6 sampler](../research/scripts/sample_v6.py) order. Exclude Berserk starts. Check IDs against the earlier November v5 and v6.1 samples, including the browser replay and short-clock games. Rebuild the current and two prior evaluations with classical Stockfish 16 at depth 12. Do not fit anything on these games.

The primary comparison gives each played turn under three seconds with zero increment equal weight. Adjust the v6.1 log odds by the two September coefficients for own and opposing clocks, each multiplied by the fraction of the last ten seconds already spent, capped between zero and one. Leave games with increment alone. Compare log loss with a draw worth half, clustering by game. Also report the equal-game estimate and the direction in each window.

Check the original wider fit separately. For live forecasts include unplayed final turns lost or drawn on time under the same clock cutoff. Keep the v6.2 timeout estimate fixed when comparing score changes. Compare the original game-weighted timeout fit with the same fit giving each turn equal weight. Report timeout bias across turns. To check broader effects take one uniformly sampled played turn after the first ply from each of the first 250 games per window. This general sample can overlap the short-clock turns.

These games can test whether a finding repeats within November. Other games from the same month informed the design. Only the earlier frozen models are in the December evaluation.

## Better move predictions and the final score

After seeing higher first-choice accuracy for Maia-3, repeat the [continuation study](next-protocol.md) with the same first branches and legal replies. Use Maia-3 with the last eight positions for both players. The reply history includes the hypothetical move. Keep omitted probability on the initial score. Fit the same regressions on September. Compare the two-ply forecast against unchanged v6.1, a single Maia-3 move, the original two-ply Maia forecast and a control that already sees the root evaluation. Treat this as exploratory. Some games also appear in the move-prediction study.

## Do more accurate move forecasts find costly mistakes?

Use the 23,212 decisions in the [move study](next-policy-protocol.md). Compare original Maia with Maia-3 and Maia-3 plus both clocks. Predict the chance that the player chooses any searched move at least 15 engine points worse than the first. Sum all qualifying probabilities and leave omitted moves out of the event. Measure paired Brier score and how often the highest-probability qualifying move was played. Check a five-point cutoff, the subset where every legal move was searched and the stricter label where the fresh evaluation after the move also confirms the drop. These are follow-ups on a known sample.

The listed-move result favored Maia-3. Check whether the effect survives a separate Stockfish 16 NNUE depth-10 evaluation of the position before and after the played move. Select at most four turns per game by hash from the move study. Count a loss of more than five engine points, including mistakes outside the original candidates. Compare the private trial's fitted Maia risk with raw listed probability and a fixed 50% blend. Repeat with clock inputs. No new calibration. Report omitted probability and Brier scores. The trial already uses earlier NNUE labels in fitting.

## Where else does the narrower clock rule change a forecast?

The first fresh check favored the narrower rule when the mover has under three seconds. Reuse the 16,000 games to check two other situations it affects. In games without increment choose one played turn by hash in each available group. In the first, the opponent has under three seconds and the mover has at least three. In the second, both have at least three seconds and at least one has under ten. Keep the same weights and depth. Both groups exclude the primary turns. Games can appear in both groups. This is a sensitivity check after seeing the primary result.

## Calibrating the warning

The independent check above found raw probability too low. This prompted one further diagnostic on the same labels. Fit separate logistic adjustments on the first four November windows and score on the last four. Compare the trial's recalibrated log odds with the same inputs plus the square roots of listed mistake probability and omitted probability. Run that comparison with original Maia, Maia-3 and clock-aware Maia-3. Include an omission-only control. Compare Brier scores with equal game weights. Because we saw aggregate results for these games before choosing the test, a gain here would still need a new sample.

## Chess.com calibration

The corrected judging sample scored better with the Lichess settings than with the original Chess.com calibration. Refit the existing six score coefficients on the 4,309 freshly analyzed fit games with the corrected ratings. Separately add the existing constrained clock and evaluation adjustment fitted on those same games. Compare both with the unchanged Chess.com and Lichess settings. Also check how much of the Lichess transfer comes from that adjustment alone. Leave the 4,341 judging games out of every fit. We have already seen aggregate performance on those games, so this comparison guides further testing.

## Separate Chess.com players

The new six-coefficient fit improved on the older site settings on the original judging set. Check that fit without changes on the [v5 reserve sample](v5-reproduction.md). Exclude games ending in December and require both players' last ratings to be available before the start. Verify no overlap with the ADR 026 players or within the reserve. Use the same eight-turn sampling rule where possible and rebuild the current and two prior evaluations at classical depth 12. This is a replication on different players from the same archive. Earlier research already evaluated this reserve with a different setup.
