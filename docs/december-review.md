# Review of the December changes

The review starts at the last tree before December 12, 2026, `6cc30d2`. It covers extraction, engines, model fitting and export, the app, recorded experiments and release checks through December 21. The initial review covered 15 earlier commits and the experimental checkpoint. The second pass checked the corrections and the new study. The rewritten series folds the fixes into the relevant changes. Earlier reports that cite `5c2808b` refer to the original December 13 tree.

The [architecture](architecture.md), [app guide](../app/README.md), [decision records](decisions/README.md) and study protocols supply the requirements. The historical v3 rules relevant here are also quoted below. Standards and spec findings overlap because the two reviews ran independently. Counts include findings fixed during review.

## Standards

### Documented behavior

1. **Checkmate could cost the winner points.** The review's [grading code](../app/src/review/grade.ts) used a fitted score after a conclusive board result. In the Fool's Mate fixture v6.1 charged the mating move 33.57 points. [The pipeline](../app/src/review/pipeline.ts) now settles checkmate and board draws exactly. A resignation or timeout leaves the position estimate intact. [Regression tests](../app/src/review/pipeline.test.ts) cover six curves.
2. **Fatal engine errors reached the completed state.** The [app guide](../app/README.md) says a missing network stops analysis. [Lazy review](../app/src/review/lazy.ts) now propagates a failed worker and [the review hook](../app/src/useReview.ts) retires its pool. A recoverable failure on one position can still leave a gap.
3. **The public output directory could collect private weights.** Selecting Maia outside trial mode could put its networks in the ordinary build. [Vite](../app/vite.config.ts) and the [asset checks](../app/scripts/search-assets.test.mjs) now separate private builds. The audited public build contained no ONNX or NNUE files. We found no evidence of prior distribution.
4. **The fast extractor could skip a move.** Architecture requires parity with replay. [Extraction](../research/swindlefish/data/extract.py) now checks the moves between annotations and replays ambiguous games. The [tests](../research/tests/test_extract.py) include a missing middle comment.
5. **Fixtures did not always describe the game the model saw.** The [v4 generator](../research/scripts/generate_v4_goldens.py) now applies training precision when scoring and substitutes a synthetic site only for the v4 fixture. The shared writer preserves the source supplied by the v5 generator. Reproduction matched the v4 model and 1,499 plies across 24 games, plus the v5 export and its 64 cases across eight games.
6. **Black's first clock could be twice the available time.** [History inputs](../app/src/model/featuresV4.ts) now use each player's start. In one berserk example Black had 90 seconds left. The previous input changed the forecast from 47.26% to 29.16% for the same available time. The correction covers the first reading and pace.
7. **Old session data bypassed input fixes.** [Stored sessions](../app/src/session.ts) now version the game list. An old list triggers a fetch while the account and selected route survive.
8. **The two v4 fitting paths disagreed.** [The fit](../research/scripts/fit_v4.py) now enforces the same player split, pregame rating check, site and depth weights, including half weights for draws. [Tests](../research/tests/test_fit_v4.py) compare both paths.
9. **Two rescorers could use a different evaluator and reuse earlier analysis.** [Chess.com scoring](../research/scripts/score_chesscom.py) and [game rescoring](../research/scripts/rescore_games.py) now use classical Stockfish 16 with a fresh game token and a board without move history for each position.
10. **Old search shards could survive a change of input.** [Stockfish 16 rescoring](../research/scripts/rescore_sf16.py) checks the sample, position, engine, network and settings. It rejects conflicts and incomplete output. A real one-row search resumed without another evaluation.
11. **An incomplete rank could support a trap claim.** [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) requires the engine's ranking of every legal reply. [The diagnostic](../research/scripts/move_selection/trap_weight_diagnostic.py) now verifies that set before measuring divergence.
12. **Engine startup and searches could hang.** The [UCI lifecycle](../research/swindlefish/engines/base.py) now bounds waits and closes failed processes. Native search matched all 1,380 ranked entries from 144 recorded browser searches.
13. **Explanations could name the wrong player or model.** [GamePanel](../app/src/components/GamePanel.tsx) identifies the player being reviewed, and [MoveInsight](../app/src/components/MoveInsight.tsx) explains the limits of scratch analysis and missing history. The architecture now distinguishes the opening fallback from material bounds.

### Design judgments

These are maintenance concerns. The first pass raised four.

- Duplicate validation of ratings and candidate lists and the same fields passed together made the two human predictors easy to change inconsistently. [Prediction context](../app/src/model/predictionContext.ts) shares validation, keys and risk calculation.
- The two rescorers duplicated their move loops. Both now call `rescore_moves`.
- A probe reached through `_pool._engines` to identify the engine. [MaiaPool](../research/swindlefish/engines/maia.py) reports the builds it used.
- String keys allowed a misspelled input to look like a missing value. [Outcome scoring](../app/src/model/forecastV5.ts) rejects unknown inputs. The v4 and clock models check their exported names in tests.

### Second pass

The two correctness findings concerned input parity. The anonymizer stripped berserk headers, and [Python history](../research/swindlefish/winprob/history.py) assumed both players started on the base clock. A 90-second start with four seconds spent became 180 and 94. Both paths now preserve the starts. No November study game had a berserk header. A custom month could also bypass the Chess.com split. The [row builder](../research/scripts/build_history_rows.py) and scorer now reject the mismatch.

Two maintenance observations remain relevant. V4 and the short-clock tree still use `?? Number.NaN` at runtime. The [v4](../app/src/model/winprobV4.test.ts) and [clock](../app/src/model/clockV62.test.ts) schema tests cover the current weights. The [ending audit](../app/bench/audit-endings.mjs) previously risked replacing historical corrections with zero changes after a rerun. It now checks corrected totals and keeps new output separate.

## Spec

### Initial findings

1. **"A missing network stops analysis."** The failed-worker path could report success using empty positions or PGN evaluations. [Retry tests](../app/src/useReview.test.tsx) now cover both cases and require a new pool.
2. **"The baseline fails G0 and is no fallback."** The historical [v3 decision](../research/scripts/fit_v3_gates.py) could revive a rejected model and report a model name as the input filename. It now retains the filename and requires earlier eligibility as well as the holdout checks.
3. **"Only information available before the move."** [ADR 026](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md) permits published Chess.com ratings when no earlier rated game is available. Otherwise the [importer](../app/src/chesscom/api.ts) estimates the opponent's change. Against 4,680 pairs with known previous ratings, the opponent estimate had median absolute error zero and 90th percentile eight points. Published values gave eight and eleven. The app discloses the source. These retrospective forecasts can still contain outcome information.
4. **"Stockfish searches reset UCI game state before each position."** Repeated searches after 1.e4 gave −34, −36, −43 and −35 centipawns with shared state. Fresh searches gave −34 each time. The two rescorers now reset between positions.
5. **"No player is seen in a fit and then judged."** Only streaming respected the Chess.com split. Both paths now enforce it. The exported v4 fit used Lichess games only.
6. **"A fresh evaluation of its FEN by Stockfish 16."** The old cache key used game and ply alone. [Regression cases](../research/tests/test_rescore_sf16.py) exercise stale, partial and mixed records.
7. **"The account report weights timed games equally."** One game with no tags could halve the average effect of one measured game. [The report](../app/src/review/report.ts) now excludes incomplete traces from the clock average.
8. **"Every other field matches the fast path."** A missing annotation after 1...e5 turned Black's −10 into White's +10 on a different ply. The fast path now falls back to replay.
9. **Count rows with a negative slope.** The guard count missed nine rows at zero evaluation. It now finds 499 of 5,969,857, or 0.00836%, still below 0.01%. No score or pass decision changed.

### Second pass

- The [source rule](decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md) must hold even when a caller supplies another month. Synthetic cases now exercise both entry points.
- A leading comment could hide a missing annotation even when the counts matched. [The extractor](../research/swindlefish/data/extract.py) now checks the move associated with each comment.
- V3.2 and later require "December 2026 re-scored with Stockfish 16". The [v3 runner](../research/scripts/fit_v3_gates.py) now rejects a raw November sample, requires all 100,000 rows of the specified December search and preserves the earlier v3.1 fallback. This older check uses different settings from the [v6.1 grading study](grading.md).
- ADR 026 calls for v3.4 at "ply 0" and without full clock history. The explanation now names the effective curve. A missing tag anywhere still disables history for the game, including earlier moves.
- The historical "Stockfish WDL" comparison uses a fixed material value. The new report retains that comparator and separately reconstructs the [Stockfish 16 formula](https://github.com/official-stockfish/Stockfish/blob/sf_16/src/uci.cpp#L200-L224) using ply. At +100 centipawns and ply 64, the proxy gives about 51.23% and the reconstruction 75%.

The review found no clear expansion beyond the requested experiments. The private trial uses one thread per search. The browser cache now keeps the halfmove clock and separates thread counts. Search timing and results need not match other browser configurations.

## What changed in the evidence

- The [ending audit](depth11-endings.json) covered 256 games at three settings. It changed 45 labels on classical 12, 44 on NNUE 12 and 44 on NNUE 11. Of these, 23, 22 and 22 were the reviewed player's moves. All 16,097 pre-move forecasts per setting stayed the same. Of [118 remaining disputes](depth11-threshold.json), depth 14 agreed with depth 12 on 74 and depth 11 on 42. Two depended on earlier history.
- The [November study](grading.md) exposed an opening prediction evicted from Maia's cache during a long review. Refreshing recently used entries fixed it. The complete replay ran again. A [rehearsal test](../research/tests/test_grading.py) also caught a NumPy boolean that prevented the decision writer from saving results. The fix changed only serialization. The stored rehearsal matches the study.
- The historical mixed-source v4 and Chess.com rescoring figures in ADR 026 have not been regenerated with isolated classical searches. Use fresh output directories before drawing new conclusions from those comparisons. The [November results](grading-november.json) concern Lichess only.

## Verification

Clean exports exercised the rewritten commits with focused Python, TypeScript, app and Node checks. Optional local engine weights were absent in the exports. The full local environment included them. The review also checked model parity, the original v5, v6 and v6.1 manifests, public and private builds, and the [grading manifest](grading-freeze.json). An independent calculation from the PGN results and recorded moves reproduced both loss averages and the largest calibration gap for all four models, the primary intervals and all human move counts.

Standards recorded 17 initial findings and four on recheck, with the checkmate penalty the most serious. Spec recorded nine initial findings and five follow-up observations, with failed analysis appearing complete the most serious.
