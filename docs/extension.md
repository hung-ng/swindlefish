# Maia-3 on December games and a smaller private build

Use dynamic eight-bit Maia-3 and the shared clock adjustment for the next private phone test. The model file shrank by 72%. The simulator used less memory and took about as long per move. The full-precision model remains the reference for move quality.

The [plan](extension-protocol.md) separates these experiments from the [December grading check](grading-december.md). We kept the public app, [original private candidate](candidate.md) and grading code unchanged. The arena test measures move prediction and warnings. It cannot tell us whether the app assigns better grades.

## Does the move predictor still work in December?

Yes, on the nine completed arenas we sampled. Both primary measures improved in every arena. We gave each game equal weight and calculated paired 95% intervals across games. A percentage point is abbreviated pp. Lower log loss and Brier scores are better.

| Measure on 2,792 decisions in 1,397 games | Original Maia trial | Full Maia-3 candidate | Change and 95% interval |
| --- | ---: | ---: | ---: |
| Played move ranked first | 45.10% | 52.08% | +6.98 pp [+5.34, +8.62] |
| Played move in top three | 76.13% | 81.14% | +5.01 pp [+3.75, +6.27] |
| Played move first on displayed list | 45.24% | 51.75% | +6.51 pp [+4.91, +8.12] |
| Move log loss | 1.697 | 1.471 | −0.226 [−0.254, −0.198] |
| Warning Brier score | 0.15027 | 0.14644 | −0.00382 [−0.00555, −0.00210] |

**The warning still runs high.** The trial predicted a mistake rate of 24.00% and the candidate predicted 24.79%. We observed 22.37%. The candidate made smaller squared errors overall despite overestimating the average rate by 2.42 pp. Keep the current coefficients fixed for a broader test before recalibrating.

The app lists up to 20 moves from classical Stockfish 16 at depth 12. A separate depth-10 NNUE search judged every played move. It found 625 moves that lost more than five [engine points](next-decisions.md). Of 103 played moves missing from the list, 81 crossed that threshold. The warning uses Maia-3's estimate of the chance of playing an unlisted move. The judge measures a change in engine evaluation. It does not observe a change in human win rate.

The [Lichess tournament feed](https://lichess.org/api/tournament) supplied the events on 21 December 2026. Starting times ranged from one to ten minutes. One event added a second per move. All others had zero increment. We selected up to 180 games per event by hash and up to two decisions per game. No game outcomes went into this comparison. We checked the moves, clock readings, time controls and ratings against the PGN export for all 102 selected games in [one event](https://lichess.org/tournament/ENaw3aFE).

The 1,178 accounts include repeat players. Keeping at most one game per account left 469 games and 936 decisions. First-choice accuracy still rose by 9.28 pp and warning Brier fell by 0.00364. This check only prevents repeat appearances within that subset. All 5,292 exported games started between 10:00 and 10:57 UTC on 21 December. This narrow window can differ from the broader [monthly archive](https://database.lichess.org/standard/list.txt). Possible overlap with December grading games remains unknown until the grading run finishes. The [verifier](../research/scripts/extension_verify.py) then checks the completed roster without changing it.

## How much should the clock matter?

Use one pair of coefficients across ratings and time controls for now. We fitted both the shared and six-group rules on 16,613 played turns from 28,000 earlier November games. Eight new windows contained 16,000 games with no game IDs among the 64,000 earlier November records we checked. The primary comparison used 9,196 played turns in 2,430 games. The mover had under three seconds and no increment.

| Model for expected score | Turn-weighted log loss | Mean overprediction |
| --- | ---: | ---: |
| v6.1 | 0.35308 | 1.88 pp |
| Previous private rule | 0.35049 | 1.01 pp |
| Shared refit | 0.34866 | 0.83 pp |
| Six groups | 0.34828 | 0.68 pp |

The shared refit reduced log loss by 0.00183 relative to the previous private rule. The paired 95% interval by game was [−0.00265, −0.00102]. The extra change from six groups was −0.00038 [−0.00090, +0.00014]. That interval includes zero. Giving games equal weight led to the same decision.

The shared refit also beat the previous private rule on 6,357 turns where neither player appeared in either development set. The change was −0.00171 [−0.00273, −0.00068]. On 12,139 live forecasts including flags, it was −0.00128 [−0.00186, −0.00071]. The timeout model stayed fixed.

| Mover rating | Starting time | Played turns | Shared minus v6.1 | Six groups minus v6.1 |
| --- | --- | ---: | ---: | ---: |
| Below 1500 | Under 3 min | 986 | +0.00071 | −0.00149 |
| Below 1500 | 3 min or more | 402 | −0.01842 | −0.01285 |
| 1500 to 1899 | Under 3 min | 2,504 | −0.00408 | −0.00425 |
| 1500 to 1899 | 3 min or more | 697 | −0.00141 | −0.00219 |
| 1900 and up | Under 3 min | 3,863 | −0.00403 | −0.00449 |
| 1900 and up | 3 min or more | 744 | −0.00959 | −0.01071 |

The original November sampler relied on the PGN headers for starting clocks. Some tournament games lacked flags for reduced starts. Restricting the test to positive base times with both opening readings equal to the base left 8,728 played turns. The shared rule still beat the previous rule by 0.00154 [0.00072, 0.00236] without refitting.

The one possible regression was for players below 1500 in short games. Its interval spans −0.00544 to +0.00686. Recheck that group in another month. We used one month for both fitting and testing and made no adjustment for multiple subgroup comparisons.

The rule applies to Lichess v6.1 with zero increment whenever either clock falls below ten seconds. An [extra check](extension-scope.json) after the primary analysis took one turn per game per group. The shared rule beat the previous rule by 0.00188 on 3,232 turns with only the opponent under three seconds. It gained 0.00171 on 4,370 turns with both clocks at three seconds or more and at least one under ten.

## How small can the model get?

We ran each export on the same 3,197 November and 2,792 December decisions. The first-choice column counts disagreements with full precision across all 5,989 decisions. The file sizes cover Maia-3 alone. The memory and timings cover both workers because the warning still needs original Maia.

| Maia-3 format | File size | First choices changed | WASM memory | Safari first result | Warm median | Warm 95th percentile |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full precision | 20.72 MB | 0 | 89.2 MiB | 350 ms | 17.48 ms | 21.02 ms |
| Half precision storage | 10.58 MB | 0 | 76.9 MiB | 428 ms | 17.79 ms | 23.46 ms |
| Eight-bit weights | 5.64 MB | 41 | 47.0 MiB | 375 ms | 25.04 ms | 27.36 ms |
| Dynamic eight-bit | 5.82 MB | 104 | 47.0 MiB | 353 ms | 17.80 ms | 20.24 ms |

Dynamic eight-bit changed 1.74% of first choices. On December games it ranked the played move first 52.00% of the time, compared with 52.08% at full precision. The paired difference was −0.07 pp [−0.46, +0.31]. Move log loss changed by −0.00008 [−0.00157, +0.00141] and warning Brier by −0.000045 [−0.000102, +0.000012]. Average absolute change in the warning was 0.097 pp. These results allow small losses or gains. Choose half precision if preserving first choices matters more than memory.

The iPhone 18 Pro simulator ran Safari 27 on iOS 27. Chrome 158 ran on the same Mac mini. In Chrome, the warm medians were 17.99 ms for full precision and 18.42 ms for dynamic eight-bit. For comparison, the original Maia worker alone used 19.3 MiB and took 2.98 ms in Safari and 2.79 ms in Chrome.

Each browser ran three rotations of five configurations. Each run used fresh workers and the same 51 positions with ratings fixed at 1500 and 1600. We report the median of each measurement across runs. The first result includes initialization and local asset loading. Warm times include board encoding, inference and messaging for the remaining 50 positions. All first choices matched between browsers for each format. Other tasks shared the machine. WASM memory covers the workers' linear buffers only. Test a physical phone before drawing conclusions about network downloads, battery use, total tab memory or review speed.

A separate Safari simulator review of seven plies took 18.2 seconds. Stockfish searched eight positions at depth 12. All three eligible warnings changed, sequential and out-of-order review agreed, the opponent's two-second clock applied the new coefficient, and checkmate scored exactly one. For the full model, WebAssembly and PyTorch agreed on every first choice across 2,792 December decisions and eight special positions. The largest absolute probability difference was about 0.00000433.

[December arenas](extension-december.json) · [Clock results](extension-clocks.json) · [November compression](extension-november-compression.json) · [December compression](extension-december-compression.json) · [Browser runs](extension-browser.json) · [Reproduction](extension-reproduction.md) · [File hashes](extension-manifest.json)
