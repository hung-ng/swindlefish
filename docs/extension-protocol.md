# Further tests of the private candidate

Keep both the [candidate](candidate.md) and [grading check](grading-december.md) fixed. Do not change the public build. Report the following experiments separately.

## Later games

Use the nine finished rated standard arenas with at least 60 seconds of starting time in the Lichess feed fetched on 21 December 2026. The list and time controls are in the [collector](../research/scripts/extension_arena.py). Take up to 180 eligible games from each in stable hash order. Require December, full starting clocks, completed play, human opponents, both ratings and complete timestamps. Use the [same decision sampling and judge](candidate-protocol.md) with up to two turns per game. No final scores enter this comparison. Compare legal top-one accuracy and mistake Brier score with the trial, weighting each game equally. Include move log loss, top-three accuracy, the displayed list, per-event results and a subset with no account repeated. Keep game IDs for overlap checks. These arenas do not represent the monthly archive.

## Time pressure

Use the two earlier November clock samples for development. Evaluate on eight new November windows at phase 0.052941, 2,000 eligible games each. Check IDs against the earlier rosters. Keep no-increment turns where the mover has under three seconds. Report turn-weighted score log loss on played moves, including game-clustered intervals, equal-game sensitivity and live forecasts including flags. Break out ratings below 1500, 1500 through 1899 and 1900 up, crossed with starting times below 180 seconds and 180 seconds up. Compare unchanged v6.1, the private correction, a pooled refit and a refit allowing both clock slopes to vary with rating and starting time. Constrain the direction of both effects. Show results for players absent from both development sets. Treat subgroup differences as exploratory.

## Smaller models

Compare the original Maia-3 export with half-precision storage, eight-bit weight storage and dynamic integer inference where supported. Use the same positions and unchanged warning coefficients. Screen the variants on November before comparing with the December results. Check file size, first-choice agreement, distribution drift, actual choices and warning scores. Measure worker startup, warm latency and WebAssembly linear memory on desktop and the available mobile simulator. Keep all weights and game-level outputs local.
