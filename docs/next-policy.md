# Predicting the human move

Test Maia-3 with recent board history in a private browser build. On
23,212 November decisions it put the played move first 52.96% of the
time, up 5.81 percentage points over the trial app's Maia policy.
The paired 95% interval was +5.25 to +6.37 points. The top-three gain
was 4.55 points, with an interval of +4.10 to +5.00.

I would keep the clock correction for experiments that need probability
estimates. It made little difference to which move ranked first.
This study measured human choices. It cannot tell us which move would
have won more games or whether the app would grade mistakes better.

[Study plan](next-policy-protocol.md) · [Aggregate results](next-policy.json) · [Reproduction](next-policy-reproduction.md) · [File hashes](next-policy-manifest.json)

## November results

Each game has equal weight. First and top three count matches with
the actual move. Log loss measures how much probability the model gave
that move, in nats. Lower is better. Stockfish ranks moves by strength
and supplies no probability of a human choosing them.

| Predictor | First | Top three | Log loss |
| --- | ---: | ---: | ---: |
| Stockfish 16 classical, depth 12 | 35.30% | 61.21% | |
| Maia, nearest rating band | 47.15% | 75.72% | 1.68471 |
| Maia-2 Blitz | 48.61% | 76.48% | 1.63852 |
| Maia-2 Rapid | 48.61% | 76.46% | 1.63894 |
| Maia-3 5M, current board | 50.77% | 78.65% | 1.54600 |
| Maia-3 5M, with history | 52.96% | 80.27% | 1.46708 |

Giving Maia-3 the preceding seven boards added 2.19 points to its
first-choice accuracy, with a 95% interval of +1.77 to +2.60. On
October's separate 3,200 decisions the same change took it from 50.66%
to 53.47%. Original Maia scored 46.53% there. October used a different
Stockfish baseline, NNUE at depth 7.

Stockfish listed the played move on 22,176 turns, or 95.47% coverage
when weighted by game. Restricting the neural rankings to the same
list of up to 20 moves reduced Maia-3 to 52.64% first and 79.17%
top three. Original Maia fell to 46.98% and 75.11%. All 1,036 omitted
moves counted as misses. Each unrestricted policy scored every legal
move, including those omissions.

## What the clocks add

We froze Maia-3 and trained four small networks on 24,000 September
games. Each network saw the same position and move features. We
changed which time inputs it could see. Results below use November's
full legal move lists.

| Time inputs | First | Top three | Log loss | Loss change from preceding row |
| --- | ---: | ---: | ---: | ---: |
| None | 52.87% | 80.31% | 1.46404 | |
| Base and increment | 52.91% | 80.36% | 1.45948 | −0.00456 |
| Also the mover's clock | 52.92% | 80.35% | 1.45776 | −0.00172 |
| Also the opponent's clock | 52.92% | 80.31% | 1.45689 | −0.00087 |

All time inputs together reduced log loss by 0.00715 nats compared
with no time inputs, with a 95% interval of 0.00489 to 0.00941.
The clocks alone accounted for 0.00259 after the base and increment.
Adding all time inputs changed first-choice accuracy by +0.05 points,
with an interval of −0.06 to +0.15. Raw Maia-3 gave its first choice
54.73% probability on average and matched 52.96%. The full correction
brought those figures to 53.12% and 52.92%.

With less than ten seconds left, 1,239 decisions in 395 games, the
loss reduction from all time inputs was 0.05787 nats, with an interval
of 0.03412 to 0.08161. At ten seconds or more it was 0.00390. Under
three seconds we had just 186 decisions and the interval included
zero. The evidence also leaves the clock benefit uncertain below
1100 and in games with base plus 40 increments of at least 480 seconds.

The [correction](../research/scripts/next_policy_clock.py) takes both
ratings, ply, check status, piece count, legal move count and Maia-3's
highest probability. The clock versions add time control and, for
each available clock, seconds left and indicators below ten and three
seconds. A 16-unit hidden layer produces eight weights for each board.
They adjust each legal move's log probability using its probability
and clipped log probability, capture, check, distance, pawn, king and
castling indicators. We trained with cross entropy for five epochs
and averaged logits over three seeds. No Stockfish line enters a fit.

## How we checked

We used eight windows per month of standard rated Lichess games.
September and October each contribute one hashed decision per game
after White's first turn. November uses the assigned review side of
the [2,000 grading games](grading.md). We chose up to 12 turns per
game by hash, after the first ply and before the unplayed final board.
That sampling retained 23,431 of 65,608 turns. We removed 219 forced
replies, leaving 1,998 games. Both clocks come from previously
completed moves or the starting clock. The archive records whole
seconds. The [sampler](../research/scripts/next_policy_data.py)
rejects repeated game IDs across months.

The [official Maia-3 5M card](https://huggingface.co/UofTCSSLab/Maia3-5M)
dates its training data through July 2025. The [released model](https://github.com/CSSLab/maia3/blob/1e13597c42d4858b7cfd7cfdae01e297263364b2/maia3/model_registry.py)
uses both ratings and no live clocks. We followed the
[authors' UCI implementation](https://github.com/CSSLab/maia3/blob/1e13597c42d4858b7cfd7cfdae01e297263364b2/maia3/uci.py)
and repeated the earliest available board when history was short.
Both [Maia-2 models](https://github.com/CSSLab/maia2) use both ratings
and the current board. The trial app's [Maia policy](v62-maia.md)
uses only the mover's rating, rounded to the nearest band between
1100 and 1900, and the current board.

The app's encoder and ONNX Runtime Web under Node matched Lc0's first
choice on all 3,200 October boards. Each Maia-2 and Maia-3 variant
matched its reference ranking through third place on 32 October boards
and eight constructed positions. The latter cover both colors, castling,
promotions, en passant and a forced reply. They do not enter any scores.

The 95% intervals use paired game means plus or minus 1.96 standard
errors. We found 343 of November's 3,947 players in the earlier
samples. In a follow-up check we dropped any game involving one of
those players. We took the remaining games in hashed ID order and
kept each player only once, counting both colors. Across 1,632 games
and 18,919 decisions, Maia-3 still gained 5.64 points over Maia on
first choices, with an interval of +5.02 to +6.26.

Other studies used these months, and the windows cover only part of
each month. The first-choice gain over original Maia persisted on the 21,122 November
positions whose board, side, castling and en passant state were absent
from the September sample, at +5.51 points. It was +5.57 points within
the original rating range. Subgroups overlap and have no correction
for multiple comparisons.

The new models ran on CPU. We have no measurements yet of Maia-3's
browser startup, download size after conversion, or latency in a full
review. The app and the frozen grading model are unchanged.
