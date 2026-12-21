# swindlefish

**A win-probability curve calibrated to humans, and a game review tool built on it.**

Every mainstream engine answers *what is the outcome of this position with perfect
play?* That is the wrong question for a human. A 1200-rated player with 45 seconds
on the clock is not facing perfect play — they are facing another 1200 with 45
seconds.

swindlefish re-reads your games with an evaluation conditioned on **your rating and
both clocks**. Paste a Lichess or chess.com username and it replays each game
position by position, running Stockfish in a Web Worker. It reports where the game
was actually decided, how much the clock cost you, and how narrow your position
was — the difference between a win one move holds and a win fifteen moves hold.

It runs entirely in your browser. There is no backend and nothing is uploaded.

## Quick start

```bash
cd app && npm install && npm run dev
```

## Which model to use

The app defaults to v2. To try a different model, set
`VITE_SWINDLEFISH_CURVE=v4` or `VITE_SWINDLEFISH_CURVE=v5` before the dev
or build command. V4 uses the game's history. Experimental v5 adds a
pregame estimate, board threats, mate distance, site calibration, draw
probabilities and the risk of losing on time.

Set `VITE_SWINDLEFISH_CURVE=v6` to try the model trained on 256,000
games sampled independently of analysis tags. Open **Why?** on a reviewed
move to see the estimated chance of a mistake before the player moved.
The [v6 results](docs/v6-experiments.md) include the comparison with v4
on games that already had analysis, where v6 lost ground.

Use `VITE_SWINDLEFISH_CURVE=v6.1` to try the classical refit.
The [v6.1 study](docs/v61-experiments.md) compares training on 256,000
and 512,000 games, tests a new human move predictor and measures the
cost of neural evaluation in the browser. See the [app settings](app/README.md)
to enable NNUE. The default remains v2 with classical evaluation.

The [browser replay study](docs/v62-experiments.md) follows whole games
through the app. It also tests two ways to predict the player's likely
moves and a separate timeout model for Lichess clocks below three seconds.
The [app settings](app/README.md#predicting-moves-and-timeouts) explain
how to try them on a finished game.

For a private review with Maia and the short clock model, use
`npm run dev:trial` from `app/` after the
[local setup](docs/v62-maia.md#local-setup). The [depth study](docs/depth11.md)
compares three Stockfish settings on complete game histories.

The [November grading study](docs/grading.md) tested 2,000 more
Lichess games. V6.1 had the lowest game-weighted log loss. Its
largest calibration gap across ten score groups was 1.84 percentage
points. The [December check](docs/grading-december.md) will test the
same model on an independent month before a release decision.

The [v5 comparison](docs/v5-experiments.md) shows where these models
disagree on games sampled before checking for analysis. V5 has yet to
establish an advantage over v4. The original v2 benchmark used
information from the move being scored. [ADR 022](docs/decisions/022-eval-alignment-defect.md)
explains why those older figures overstate accuracy.

## Move recommendations

Swindlefish grades played moves. Earlier experiments did not establish
that it could choose better practical moves than Stockfish. See the
[original investigation](docs/research-closure.md) and the
[new tests of traps and human mistakes](docs/v5-experiments.md#human-moves).

## Known limits

The [December review](docs/december-review.md) covers input errors,
search settings and which earlier results need a new run. The first
two limits below describe the published v2 curve.

- **The low-rating scramble corner is mis-levelled.** At ≤1000 rated with under 10
  seconds, the fitted curve runs 0.445→0.588 against an empirical 0.234→0.375.
  That corner is 0.24% of the corpus and the fit trades it for global accuracy.
  Monotonicity is fixed there; calibration is not.
- **Coefficients are not individually interpretable.** The clock terms correlate at
  ~0.985, and one flipped sign between v1 and v2 while predictions improved
  throughout. Judge the clock effect from plotted curves, not coefficients.
- **Accessibility is unverified.** No screen-reader or keyboard-navigation audit
  has been done.
- **chess.com review takes minutes.** Their archives carry no server-side analysis,
  so every position must be searched locally.

## Research setup

The app needs none of this — the coefficients ship as source, so it builds from a
fresh clone.

```bash
uv sync --extra dev                            # pytest and ruff included
uv run python research/scripts/fetch_maia.py   # 11MB of weights, not committed
# Stockfish is installed separately (brew install stockfish)
```

Keep game records, engine binaries, converted networks and intermediate fits
under the ignored `data/` and `engines/` directories. The
[artifact guide](docs/artifacts.md) explains which exports belong in Git
and how to check a regenerated report.

**Layout:** `app/` the review tool · `research/` the Python fit, scripts and tests.

## Documentation

[`docs/`](docs/) holds the architecture, the ADRs, the research closure write-up and
the original design — see [`docs/README.md`](docs/README.md) for what each is for.

## Fair play

Post-game analysis is a study tool and unambiguously fine. **A real-time version
running alongside a live game is engine assistance and is cheating.** This is
deliberately a post-game tool, and that boundary is a design decision rather than a
missing feature.

## Licence

GPL-3. The app ships Stockfish compiled to WebAssembly, which is GPL-3, and the
project builds on that ecosystem.
