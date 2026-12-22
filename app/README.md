# Swindlefish Practical Review

A client-side review tool: paste a Lichess or chess.com username, and it re-reads
your recent games with an evaluation calibrated to *humans* — your rating, both
clocks — instead of to perfect play.

## What the two readings mean

The engine evaluates the board. The practical score estimates how much
of the point a player will earn against another human. A player can be
winning on the board and still struggle to convert with seconds left.

Narrowness is a separate count of the moves that preserve a win among
the candidates searched. The app grades moves and makes no move
recommendations. [ADR 024](../docs/decisions/024-divergence-flag-read-maia-not-stockfish.md)
explains why the earlier move-selection study warrants another look.

k appears as a compact `▲` on narrow moves and in full in the selected move's
detail. A decisive practical loss uses `▼`; other cost wording stays out of the
score. A mating move can still carry `▲` when the win was narrow, but never `▼`:
the no-legal-moves terminal state is graded as checkmate rather than as an empty,
neutral engine result. **Why?** opens the full figures over the move list.
Press Tab to focus the details, then use the arrow keys to scroll.
Escape closes the panel and returns focus to the button. Narrowness
describes the move, so it appears in the move list and detail panel.

The picker uses familiar chess notation (`180+1` becomes `3+1`, a draw becomes
`0.5-0.5`) and compact Won/Lost/Draw rows with a quiet Checkmate, Time, or
Resignation tag. Draws similarly name Stalemate, Repetition, 50-move rule,
Insufficient material, or Agreement when the board or source proves the reason;
`Time / material` identifies a fallen flag when the opponent could not mate. An
unknown reason stays blank. It does not show move counts or predict analysis time. In
the workspace, SAN and time spent read together, each displayed move gets a quiet
Web Audio click, and captured material uses the same Cburnett piece artwork as the
board. Selected-move context names the actual mover instead of calling anyone
`you`, and the overlay reports move cost. Audio failure is silent and
never blocks navigation.

## Reading a review

The board score estimates expected points for the reviewed player. After
each move it uses the new position, updated clocks and the next player's
perspective. Move cost holds the clocks fixed. Models that use game
history also keep that history fixed when grading the move. The change
in the bar can therefore differ from the cost of the move.

Chess.com publishes post-game ratings. For a rated game with an
earlier rated game in the same time class, the review uses the owner's
previous rating and estimates the opponent's starting rating from the
published changes. Otherwise it uses the published ratings. **Why?**
identifies which source the review used. Either can reflect the result.
Research fits require prior ratings for both players.

When an export lacks clock readings, the review hides uncertain move
times and skips the whole-game clock comparison. In an incomplete game,
the parser can carry a previous reading forward. The display treats a
repeated value as unknown until that player's clock changes. It needs
two known readings to show the time spent on a move. Fully recorded
games keep repeated values, including moves that took zero seconds.

Once analysis finishes, **Game** shows the score over time, move counts
by grade and up to three turning points from that game. **Moments** can
flag a missed narrow win when three or fewer of the moves searched
would have kept the win.

For games with complete clocks, **Game** also shows what happens to the
estimate if the reviewed player's clock moves up to ten seconds toward
its starting value. It averages the change across that player's decisions
and links to the largest increase, if any. A player who gained time
through increment can see a negative change.

## Model settings

V2 is the default. Set `VITE_SWINDLEFISH_CURVE` when starting the app
or building it. For example, `VITE_SWINDLEFISH_CURVE=v4 npm run dev`
uses [game history](../docs/decisions/026-curve-v4-gradient-boosted-trees-on-game-history.md).
When history is missing, v4 falls back to
[v3.4](../docs/decisions/025-curves-fit-on-the-stockfish-16-eval-scale.md).
You can also select v3.4 directly.

Run `VITE_SWINDLEFISH_CURVE=v5 npm run dev` from this directory to try
the [experimental curve](../docs/v5-experiments.md).
Open **Why?** on a move to see the win, draw and loss estimates when the
game has the required history. The flag estimate concerns the person
about to move.

Run `VITE_SWINDLEFISH_CURVE=v6 npm run dev` for the
[broader fit and mistake predictor](../docs/v6-experiments.md). On your own
moves, **Why?** can also show the estimated chance of a mistake before
the move. It needs both ratings, a time control, clock history and a
complete candidate search with at least two legal moves. This estimate
doesn't change move grades or the score bar.

Use `VITE_SWINDLEFISH_CURVE=v6.1 npm run dev` for the
[classical refit](../docs/v61-experiments.md). It shares v6's separate
mistake estimate. To try v6 with neural evaluation, run
`VITE_SWINDLEFISH_EVAL=nnue VITE_SWINDLEFISH_CURVE=v6 npm run dev`.
The switches work with `npm run build` too. NNUE adds a 40 MB file and
uses up to two single-threaded workers. A missing network stops analysis.
Classical and NNUE searches have separate cache keys and risk models.
The two-sided difficulty experiment runs offline.

### Predicting moves and timeouts

For the private trial, first follow the
[Maia setup](../docs/v62-maia.md#local-setup). From `app/`, run
`npm run dev:trial` for full Maia, v6.1, the last-three-seconds
clock model and classical Stockfish at depth 12. The trial uses
the same v6.1 score model for all three search settings. Its workers
each use one Stockfish thread. Open
**Why?** on a completed move to see the evaluator and depth.

| Search | Run locally | Private build directory |
| --- | --- | --- |
| Classical depth 12, default grading | `npm run dev:trial` | `data/trial/` |
| NNUE depth 12, neural grading | `VITE_SWINDLEFISH_EVAL=nnue npm run dev:trial` | `data/trial-nnue/` |
| NNUE depth 11, quick first pass | `VITE_SWINDLEFISH_EVAL=nnue11 npm run dev:trial` | `data/trial-nnue11/` |

Replace `dev:trial` with `build:trial` to build any of the three.
Each has its own folder under the repository root. Keep these
builds private because they contain local Maia models. Running
`npm run build` with no overrides still makes the standard v2 build.

NNUE adds a 40 MB network at both depths. Depth 11 has its own cache.
Treat its grades as provisional. Rerun the game at NNUE depth 12
before relying on a mistake call or narrow win. See the
[matched depth study](../docs/depth11.md) before interpreting those
differences.

To try the [compact predictor](../docs/v62-human.md) and the
[short clock model](../docs/v62-clock.md) together, run this command
from `app/` with the dependencies installed.

```bash
VITE_SWINDLEFISH_CURVE=v6.1 VITE_SWINDLEFISH_POLICY=human VITE_SWINDLEFISH_CLOCK=last3 npm run dev
```

On an eligible reviewed move, open **Why?** to see up to three
likely moves. The percentages cover the moves Stockfish searched,
up to 20. The player can choose a different move. The policy reads
the position before the move. A missing clock tag anywhere in the
game disables history-based forecasts. Chess.com reviews also carry
the rating caveat described above. The separate mistake estimate can
change. Move grades stay the same.

Omit `VITE_SWINDLEFISH_POLICY` to keep the original v6 mistake
estimate. The compact predictor works with v6 and v6.1. Set the
option to `maia` for a private build with the full networks, after
[preparing the local files](../docs/v62-maia.md#local-setup). The worker
loads one rating band at a time. If it fails, reviews can still use
the original estimate. Keep builds with Maia weights local.

The clock option applies only to Lichess games with v6.1. Below three
seconds it changes the probability of flagging and the live result
forecast. Omit `VITE_SWINDLEFISH_CLOCK` to keep the v6.1 estimates
at all times. See the [replay results](../docs/v62-experiments.md)
for the limits of both experiments.

## Running

`app/` is a single npm package with no workspace, so install and run from here:

```bash
npm ci
npm run dev
```

No backend. Games come from the Lichess and chess.com export APIs; Stockfish runs
in a Web Worker. Components, design tokens and the model port all live under
`src/`.

## Verification

```bash
npm test
npm run build
```

The [v2 tests](src/model/winprob.test.ts) check the coefficients and
require all 9,408 predictions to match Python within `1e-9`. After a
refit, update the coefficients and regenerate the reference cases from
the repository root.

```bash
uv run python research/scripts/generate_winprob_goldens.py
```

### Verified in a browser

Both integration points were exercised against the real thing:

- **Stockfish WASM** returns 20 ranked candidates at depth 12 through the `Engine`
  class. Cost is **~4.6s for a middlegame position**, and ~63s for the start
  position — a 20-way search from the opening is the worst case there is. The
  original "1–3s per position" estimate was optimistic, which is why analysis is
  lazy (below).
- **The Lichess export API** returns games with `%clk` on every ply. `%eval` is
  present only on games Lichess has analysed; the parser returns `null` for the
  rest and the engine supplies the evaluation. Live figures from three EricRosen
  games — clock tax 0.0025 at a comfortable 3+0 position against **0.35** at a
  1-minute bullet position, the clock effect in real data — **are superseded**:
  a later fix corrected which clock reaches the model (each ply is now scored at
  the mover's *pre*-move reading, not the post-move `%clk` tag), so every graded
  cost and Clock Tax figure moved. The direction of the effect stands; the two
  numbers have not been recomputed against the corrected pipeline.

### Rendered verification

With Vite running and cmux available, run `scripts/rendered-checks.sh <url>`
from `app/`. It loads nine local review fixtures at four viewport sizes,
including 390×844. The fixtures work without a username or an engine search.
The current tabs are **Moments**, **Moves** and **Game**.

The table records the earlier two-tab layout on 2026-08-04. That check
used the completed 136-ply Lichess game `respects_55 vs DrNykterstein · 180+0`,
long enough to test scrolling in the move list.

| Check | 1280×720 | 1440×900 | 820×1180 |
|---|---|---|---|
| Page does not scroll | ✅ | ✅ | ✅ by design |
| Board visible | ✅ | ✅ | ✅ |
| Transport visible | ✅ | ✅ | ✅ |
| Both player strips | ✅ | ✅ | ✅ |
| Evaluation rail visible | ✅ | ✅ | ✅ |
| Move table scrolls internally | ✅ | ✅ | n/a |
| Two tabs (Moves / Summary) | ✅ | ✅ | ✅ |

820×1180 is the responsive fallback, where the layout stacks and the page *is*
allowed to scroll by design; board and transport stay together, and the move
table scrolls with the page rather than internally.

**Not covered by this script, and not covered by any automated gate.** Rendered
inspection cannot establish accessibility
compliance. Contrast ratios, browser zoom, real screen-reader output, and
pointer-versus-keyboard tab operation in a real browser **remain outstanding** —
they have not been checked manually either, and nothing here should be read as
evidence that they pass.

## How a review loads

Both sites can supply clock readings. Lichess can also include engine
evaluations in an analysed game. When those are present, the app can
show preliminary scores while Stockfish searches for alternatives.
Chess.com games need local searches for the scores as well. The app
checks up to three monthly archives for recent Chess.com games.

Grading one move needs the position before it and the position after
it. For Chess.com, the engine searches these pairs for the reviewed
player first. For Lichess, it works outwards from the current position.
The progress indicator updates as searches finish. A long game can
take several minutes.

Move navigation stays locked until every position is ready. The summary
and whole-game clock comparison also wait for analysis to finish.
The public build uses classical Stockfish 16 at depth 12 and searches
up to 20 candidates for the reviewed side. The narrowness thresholds
were measured at those settings. See [private search options](#predicting-moves-and-timeouts)
for the depth-11 and depth-12 NNUE trials.

## Validation

The original evaluation used information from the move that the model
was supposed to predict. [ADR 022](../docs/decisions/022-eval-alignment-defect.md)
explains the alignment issue. The [v5 experiments](../docs/v5-experiments.md)
compare models on matched pre-move positions. The December check is pending.
