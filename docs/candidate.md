# Maia-3 in a private review build

I would advance the move predictor and the mistake warning to a later-month test. Keep the clock adjustment experimental. It reduced score error on the targeted turns overall, but the earlier model was already well calibrated for the players we could isolate from previous samples.

The [test plan](candidate-protocol.md) uses 12,000 Lichess games from eight November 2026 windows. None of their IDs appeared in the 52,000 earlier November games we checked. All coefficients and networks came from earlier studies. We left the public app and the [December evaluation](grading-december.md) unchanged.

The protocol required full starting clocks. The archive headers missed some reduced starts. Restricting the sample to games with a positive base time and both opening clock readings equal to that base left 11,714 games. With the same forecasts, first-choice accuracy improved by 5.81 pp on 3,129 decisions, warning Brier fell by 0.00496, and score log loss fell by 0.00179 on 6,811 qualifying turns. The tables below retain the original sample.

## Moves and warnings

We sampled up to two decisions per game from 1,600 games. Three games supplied only one eligible decision. The table gives each game equal weight. Each interval compares the two models on the same games.

| Measure on 3,197 decisions | Original trial | Candidate | Change and 95% interval |
| --- | ---: | ---: | ---: |
| Played move ranked first | 48.00% | 53.81% | +5.81 pp [+4.37, +7.26] |
| Played move in the top three | 76.88% | 80.56% | +3.69 pp [+2.48, +4.90] |
| Played move first on the displayed list | 48.06% | 53.50% | +5.44 pp [+4.03, +6.85] |
| Move log loss | 1.652 | 1.440 | −0.211 [−0.236, −0.186] |
| Warning Brier score | 0.16265 | 0.15771 | −0.00494 [−0.00658, −0.00330] |

The warning estimates the chance that a player will lose more than five [engine points](next-decisions.md) on the next move. A separate Stockfish 16 NNUE search at depth 10 identified 822 such moves. It checked every played move, including the 147 absent from the classical depth-12 search list. Of those 147, **127** crossed the threshold. Ignoring them would miss a substantial source of mistakes.

The candidate uses the original trial warning, Maia-3's probability outside the list and its probability of a costly listed move. Only the displayed move probabilities get rescaled to sum to one on the list. Average predicted risk went from 25.06% to 25.99% against 25.69% observed. In additional comparisons the candidate also beat simple recalibration and the same type of warning using only original Maia. Lower Brier scores mean smaller squared probability errors. The labels depend on search depth and evaluator.

## When time runs out

The clock rule adjusts expected points on Lichess without increment when either clock falls below ten seconds. It leaves the timeout calculation alone. Across 12,540 clock rows, the TypeScript score, live forecast and timeout probability matched the Python calculations to within 4 × 10⁻¹⁶. The 3,114 rows outside the rule kept their original forecasts.

| Turn-weighted score log loss | Turns | Trial | Candidate | Change and 95% interval |
| --- | ---: | ---: | ---: | ---: |
| Played, mover under three seconds, no increment | 7,075 | 0.40141 | 0.39971 | −0.00170 [−0.00325, −0.00014] |
| Same clock limits, including final flags | 9,328 | 0.33819 | 0.33708 | −0.00111 [−0.00226, +0.00004] |
| One general turn per sampled game | 2,000 | 0.57904 | 0.57889 | −0.00014 [−0.00032, +0.00003] |

On the first row, average overprediction fell from 1.62 to 0.74 percentage points. Loss fell in seven of eight windows. The difference remained favorable when accounting for players appearing in several games. Giving each of the 1,814 games equal weight also favored the change. The other two turn-weighted intervals include zero. The general comparison has few positions where the rule can change a prediction.

## What happens with different players?

After the primary comparison, we removed players in the September and October v6 windows, November v5 and v6.1 rosters and previous November clock sample. We then took at most one game per remaining account, in order of hashed game ID. This left 5,699 games. It cannot rule out overlap with the original training data of the pretrained networks.

* On 1,521 decisions from 762 games, first choices improved by 5.77 percentage points [3.76, 7.79]. Warning Brier score fell by 0.00455 [0.00208, 0.00702].
* On 2,371 played turns under three seconds without increment, clock log loss rose by 0.00059 [−0.00290, +0.00407]. Mean bias went from −0.06 to −1.02 percentage points. The original forecast had little bias to correct.
* The typical conditions differed. Across these turns the mean mover rating was 1,816 and mean starting time was 108 seconds. On the other 4,704 turns the corresponding means were 1,929 and 85 seconds. This comparison cannot establish why the effect differed.

The intervals account for repeated turns within games. They do not adjust for multiple comparisons. A later test should report the clock result by starting time and rating and retain the separate check on players.

## What the browser pays

The [private build](../app/candidate/build.mjs) runs a second one-thread WebAssembly worker alongside the original Maia worker. Maia-3 uses both ratings and up to eight pre-move positions. It adds a 20,719,415-byte ONNX file. The original 1500 model is 3,483,882 bytes. The new worker releases its session after a minute idle. If it fails or times out, the review keeps the trial prediction.

| Worker configuration | First prediction | Warm median | Warm 95th percentile | WASM memory |
| --- | ---: | ---: | ---: | ---: |
| Original Maia | 203 ms | 2.84 ms | 3.55 ms | 19.3 MiB |
| Maia-3 | 673 ms | 15.80 ms | 16.52 ms | 69.9 MiB |
| Both in parallel | 688 ms | 16.11 ms | 16.96 ms | 89.2 MiB |

The [benchmark](../app/candidate/bench.mjs) ran in desktop Chrome 158 on the Mac mini while native searches ran. Each cell gives the median across three runs in rotating order with freshly created workers. Each run used one cold and 100 warm requests, a fixed rating pair and the same positions. Cold time includes worker startup, local asset loading and the first result. Warm time includes board encoding, inference and messaging. Both workers run during Stockfish analysis, so these times do not add directly to review latency. Linear memory measures allocated WebAssembly buffers. Total tab memory also includes the JavaScript heap, Stockfish and the UI. Phone speeds and network downloads remain unmeasured.

A later cache test found that predicting another move could evict an opening the reviewer had just revisited. The worker now refreshes that entry. Replaying the full sample after the fix reproduced every saved prediction. Browser measurements describe the original runs.

One eight-ply browser review ran nine real Stockfish searches and produced four updated warnings. Out-of-order and sequential review agreed using the same searches. Separately, Node ran the same WASM policies and app modules across all test positions. The Maia-3 export agreed with PyTorch on every first choice across 3,205 cases, including eight special positions. The largest absolute probability difference was 0.00000481.

[Aggregate scores](candidate-results.json) · [Browser runs](candidate-browser.json) · [Reproduction](candidate-reproduction.md) · [File hashes](candidate-manifest.json)
