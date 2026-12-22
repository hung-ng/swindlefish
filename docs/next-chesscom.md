# Replaying the historical Chess.com comparison

We can reproduce [ADR 026](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md) on its original inputs. The corrected engine setup changes the estimates. Use the new comparison when judging transfer to Chess.com.

## Two things changed

We kept games and sampled plies fixed. The old archived searches could use another evaluator or carry search state across positions. The [December review](december-review.md) identified both problems. We used the same classical Stockfish 16 binary, depth 12, one line, one thread, 16 MB hash and a fresh game state for each FEN. We rebuilt each selected position and up to ten earlier evaluations. Repeated FENs can reuse the exact same result. On 34,611 judging turns, 32,947 current evaluations changed and 166 mate indicators changed. This comparison cannot separate the effects of the evaluator and search state.

We also checked the pregame rating of each player against games that had already finished at the target game's UTC start. In two cases a different game finished after the target had started but before it ended. Both were in the judging sample. Fixing those two inputs changed v6.1 log loss by about 0.000003. The historical comparison below retains the original rating assignment in the first three rows.

| Change on the same 34,611 turns | V4 loss per turn |
| --- | ---: |
| Archived search and published postgame ratings, original scoring | 0.55368 |
| Archived search and previous ratings, original scoring | 0.56495 |
| Archived search and previous ratings, current v4 guards | 0.56492 |
| Fresh search and ratings available at the start, current v4 guards | 0.57214 |

The first two rows reproduce ADR 026 to five places. The lower loss with postgame ratings reflects information about the result. The current v4 evaluation includes mate and material checks. The other tables below give each game equal weight.

The 4,309 fitting games and 4,341 judging games have no player in common. A game enters only if both players belong to its assigned half and both prior ratings are available. The fitting games match the earlier Chess.com calibration roster. These games come from an existing stratified sample. They cannot establish accuracy across the entire site or measure performance on users whose archive has no earlier games. All forecasts here are conditional on a move being played.

A separate replay of the original PGNs matched the moves, clock readings, time controls and results for all 8,650 games. A second UCI client reproduced all 346 spot checks of the fresh evaluations.

## Comparing the models

| Model and settings | Log loss on 4,341 judging games |
| --- | ---: |
| V2 aligned refit | 0.58580 |
| V3.4 | 0.57950 |
| V4 | 0.57229 |
| V6 | 0.56648 |
| V6.1 with its existing Chess.com settings | 0.56312 |
| V6.1 with the full Lichess settings | 0.56147 |
| V6.1 with only the first Lichess calibration | 0.56067 |
| V6.1 with a fresh Chess.com calibration | 0.56082 |
| Fresh calibration plus the clock and evaluation correction | 0.56095 |

V6.1 improved on v4 by 0.00918 and on v6 by 0.00336. For the comparison with v4 the paired 95% interval for the change was −0.01319 to −0.00516. Accounting for both players across games gave −0.01346 to −0.00489. There were 5,542 distinct players, with up to ten games each. The point estimate favored v6.1 in all three time classes. In bullet the player-adjusted interval included zero.

To approximate the app, we used one exact rating per game, choosing the owner by hash. We estimated the opponent's prior rating using the owner's rating change. This moved v6.1 loss by −0.00019, with an interval of −0.00086 to +0.00048. Using both published ratings instead took loss to 0.53473. That apparent gain illustrates how much the result can leak through published ratings.

## Refitting on fresh evaluations

After seeing the Lichess settings beat the original Chess.com settings, we [specified a refit](next-followup.md) and repeated the six-coefficient calibration on the corrected fit games. We kept the trees fixed. The calibration adjusts the engine forecast and rating gap by phase, with a short-game rating term and a term for color. A separate variant also fits the constrained clock and evaluation correction.

The new six coefficients lowered log loss by 0.00229 versus the old Chess.com settings. The paired interval for the change was −0.00359 to −0.00100. The maximum calibration error across turn-level quantile bins fell from 4.36 to 1.84 percentage points. Against the full Lichess settings the change was −0.00065, with an interval of −0.00202 to +0.00071. Several settings were close. The smallest loss alone does not establish which will perform best on new players.

## A second set of players

We then [checked the saved settings](../research/scripts/followups/next_reserve.py) on the v5 reserve, which earlier research used with different searches. Of 500 archived games, four ended in December and were excluded before replay. None was among the 480 reserve games with ratings. All 480 had both ratings available before the start. No participant appeared twice or in ADR 026.

The same sampling rule yielded 3,815 played turns. We rebuilt the current and two preceding evaluations required by v6.1 with classical Stockfish 16 at depth 12. No scores from the previous reserve comparison entered the forecasts.

Loss fell from 0.56865 with the original Chess.com settings to 0.56764 with the new fit. The interval for the change was −0.00574 to +0.00372. Full Lichess settings scored 0.56739 and the first Lichess calibration alone scored 0.56700. These results leave the choice unresolved. Keep the saved site settings for now and compare the simpler alternatives again on a larger group of new players. See the [reserve report](next-reserve.json).

## What the player profiles contain

We constructed profiles separately for bullet, blitz and rapid. The rating features use the available count of earlier rated games, recent trend and volatility. For style, we used up to 20 earlier games with clocks and complete move histories. We excluded games crossing the player split. The inputs cover early time spent, time trouble, flags, checks, captures, losing points after a sustained material lead and recovering points after a deficit. A lead means at least three material points on two consecutive turns for that player. It does not guarantee a winning position.

We divided the style totals by the number of observed games plus ten. This shrinks sparse histories toward zero. We oriented each difference toward the side to move. Each fit starts with the original Chess.com log odds and an intercept. The reference fits those two coefficients alone. The placebo draws a donor from earlier games of the same time class and 200-point mean rating band, with replacement. It excludes games involving either participant. Where no donor qualifies, the differences are zero.

Of 4,341 judging games, 3,331 had style history on at least one side and 563 on both. Only 486 had at least five prior style games for one player. We found a donor for 4,282 games. The available archives are a sample of earlier games, so the counts measure coverage as well as experience.

The recalibrated reference scored 0.56187. Adding rating history gave 0.56160, style alone 0.56194 and both 0.56167. The combined change was −0.00021, with a paired interval of −0.00103 to +0.00062. Against shuffled profiles it was −0.00059, with an interval of −0.00169 to +0.00051. Among the 486 games with more history the estimate was close to zero and less precise. The data do not justify requiring personal archives to score a game.

[All estimates and intervals](next-chesscom.json) · [Search](../research/scripts/next_chesscom_search.py) · [Input audit](../research/scripts/followups/next_chesscom_check.py) · [Profiles](../research/scripts/next_profiles.py) · [Comparison](../research/scripts/followups/next_chesscom.py) · [Reproduction](next-reproduction.md#chesscom)
