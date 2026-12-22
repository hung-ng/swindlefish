# Do better move predictions improve the score forecast?

On the November samples neither a two-move simulation nor a small neural forecast beat unchanged v6.1 with confidence. The [human move study](next-policy.md) had a clearer result because it asked which move a player would choose. Expected points also depend on everything that happens afterward.

## Two moves on a common set of branches

We used one non-forced decision per game from the [earlier continuation sample](v61-reproduction.md). September supplied 2,400 training games, October 800 checks and November 1,200 tests. We chose branches without looking at the played move or the time spent.

From the initial Stockfish list of up to twenty moves, we took the original Maia policy's top three and included Stockfish's first choice if missing. The November trees contained 3,917 first moves. Stockfish 16 classical at depth 7 scored the first candidates and all legal replies. Checkmate and automatic draws used the terminal result. The leaf score always refers to the original mover. We kept unexpanded probability on the initial evaluation, following the [published search implementation](https://raw.githubusercontent.com/alkrol18/probabilistic_chess_eval/main/peb/expectimax.py). The original policy put 76.0% of first-move probability on the expanded moves, versus 77.8% for Maia-3.

For the [Maia-3 follow-up](next-followup.md), the last eight boards for a reply end with the hypothetical first move, with the players' ratings reversed. This tests whether changing probabilities helps on the same branches. The first implementation ran the two policies with separate searches. We replayed all 4,400 decisions using a single stored tree for each, with 14,430 first branches and 454,995 legal replies in total. Both policies reproduced every original branch summary and both aggregate reports exactly. A policy selecting its own branches could differ. Neither search models the time spent on a hypothetical move. The starting forecast already knows the clocks.

We fit the same penalized logistic regression to the v6.1 log odds, an intercept, the root engine score and the change from the root to each candidate estimate. Controls separately used just a scale and intercept, or included the root score. The engine control takes the first engine move and best reply. Uniform weights spread the original expanded mass equally over those first moves, then equally over each one's legal replies.

| Forecast | November log loss |
| --- | ---: |
| Unchanged v6.1 | 0.596221 |
| Fitted scale and intercept | 0.597161 |
| Also include the root score | 0.597336 |
| Engine line | 0.597281 |
| Uniform weights | 0.597261 |
| Maia, one move | 0.597114 |
| Maia, two moves | 0.596919 |
| Maia-3, one move | 0.597185 |
| Maia-3, two moves | 0.596886 |

The two-move Maia-3 estimate improved on the one-move fit by 0.000299. The paired 95% interval for that change was −0.000559 to −0.000040. Against unchanged v6.1 the change was +0.000665, with an interval of −0.000699 to +0.002029. Changing only the two-move policy from Maia to Maia-3 gave −0.000034 with an interval of −0.000268 to +0.000201. The extra searches have no demonstrated benefit over the original forecast here. The small training sample, shallow branches and unexpanded moves limit the test.

[Original controls](next-lines.json) · [Maia-3 comparisons](next-lines3.json) · [Tree builder](../research/scripts/next_lines.py) · [Reweighting](../research/scripts/next_lines3.py)

## A neural score model

We trained paired networks on 511,701 decisions, up to two from each of 256,000 Lichess games from January through August. The context model takes v6.1's inputs, including rating, time, recent play, board geometry and the engine's current and preceding evaluations. We added transforms of evaluation and time, plus a missing-history indicator. The board model also gets 768 binary piece-square inputs oriented toward the mover. This is a small feed-forward network with 48 and 24 hidden units. History is summarized in the input columns. A network reading the entire game could behave differently.

Both networks trained for nine epochs with one fixed seed. Each draw contributed two examples of weight one half, one for either outcome. We calibrated each network and its blend with v6.1 on 32,000 September games. The blend permits up to half weight on the neural log odds. We checked October and reported November separately. Training evaluations were classical depth 6. The October and November comparisons used depth 12.

| Forecast | November loss on 1,600 games | Paired 95% interval for change vs v6.1 |
| --- | ---: | ---: |
| v6.1 | 0.574071 | |
| Context | 0.576884 | −0.000135 to +0.005762 |
| Context and board | 0.577300 | +0.000153 to +0.006305 |
| Blend with context | 0.573790 | −0.001696 to +0.001133 |
| Blend with context and board | 0.573853 | −0.001732 to +0.001295 |

Adding the piece squares to the network gave a change of +0.000416, with an interval of −0.001178 to +0.002009. The blends had smaller point estimates than v6.1 but wide intervals.

The board network sometimes moved the wrong way when we raised a single input. Among 12,294 eligible non-mate turns, giving the mover 50 more centipawns reduced its forecast 15 times. Adding five seconds reduced it 1,879 times. We held related fields fixed, so these are local sensitivity checks. They do not tell us how often a real review would show the same problem. Before proposing a replacement, check the direction of these effects and repeat with more than one seed.

[Neural results](next-neural.json) · [Training and audit code](../research/scripts/followups/next_neural.py) · [Reproduction](next-reproduction.md)
