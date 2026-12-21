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
neutral engine result. **Why?** opens the full figures over the move list rather
than resizing it, and there is no separate Position tab. Narrowness deliberately
does **not** appear
beside the two readings: a sentence about how few moves held the win, set next to
a percentage, reads as a hedge on that percentage. It is a property of a move, so
it lives with the moves.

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
perspective. Move cost holds the mover's clocks and history fixed. A
change in the bar can therefore differ from the cost of the move.

Chess.com publishes post-game ratings. When the archive contains an
earlier rated game in the same time class, the review uses the owner's
previous rating and estimates the opponent's starting rating from the
published changes. Otherwise it uses the published ratings. **Why?**
identifies which source the review used. Either can reflect the result.
Research fits require prior ratings for both players.

The clock comparison moves the reviewed player's clock up to ten seconds
toward its starting value. The summary averages the effect across decisions
and links to the largest positive change. A player who gained time through
increment can have a negative effect. The account report weights games with complete clock traces equally. Thrown narrow wins still count winning positions with
three or fewer winning moves where the player lost the win.

V2 is the default. Run `VITE_SWINDLEFISH_CURVE=v5 npm run dev` from this
directory to try the [experimental curve](../docs/v5-experiments.md).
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
npm install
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

The model port is pinned to the Python implementation by generated goldens (9,408
cases; the port agrees to 3.3e-16). If the curve is ever refit, regenerate them and
update the committed coefficients together:

```bash
uv run python research/scripts/generate_winprob_goldens.py
```

`src/model/winprob.test.ts` asserts the two agree, so they cannot drift
silently.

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

**2026-08-04.** `scripts/rendered-checks.sh <url> <username>` measures the
workspace's layout requirements at fixed viewports. cmux's WKWebView has no viewport
emulation, so each target size is measured inside an iframe pinned to exactly
that size — the document inside reports the real `innerWidth`/`innerHeight`, so
`100dvh` and every media query resolve as they would in a browser window.

Measured against `respects_55 vs DrNykterstein · 180+0`, a 136-ply Lichess game,
analysis complete. A different game changes the move-table result, which only
means something once the score is long enough to overflow the rail.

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

## Lichess and chess.com differ in one way that matters

Both ship `%clk` on every ply, which is the input the whole product depends on.
The difference is evaluations:

| | Lichess | chess.com |
|---|---|---|
| `%clk` | yes | yes (decimal seconds) |
| `%eval` | on analysed games | **never** (0 of 588 in a real archive) |
| Time to first grade | ~1 ms, seeded from the PGN | one search pair, ~8 s |
| Time to Clock Tax | immediate | after the whole game |

So a Lichess review is graded before the engine starts and the engine only adds
narrow badges, while a chess.com review has to search every position. There the
reviewer runs in `playerMovesFirst` mode: grading your move at ply *i* needs
searches at both *i* and *i+1*, so it walks outward in pairs and completes one of
your moves every two searches instead of every four.

**chess.com review is slow, and the arithmetic is unforgiving.** At ~4 s per
search, an 81-move game (162 plies) is around ten minutes to analyse in full, and
Clock Tax only appears at the end because it describes the whole game. Your moves
do appear from the first pair onward, so it is usable while it runs — but this is
minutes of work, not seconds, and short games are a much better experience than
long ones. Reducing depth would fix the wait and was rejected: the narrowness
thresholds were measured at depth 12 / multipv 20, and changing them would detach
the badge from its evidence.

chess.com's API is also paginated by month rather than "last N games", so
`fetchRecentGames` walks backwards through up to three monthly archives — a
single archive can be several megabytes.

## Analysis is lazy

A search costs seconds, so analysing a whole game front-to-back would leave the
user staring at a spinner for minutes — and would compute the position they are
looking at *last*. Instead `reviewGameLazily` expands outward from the visible ply
(forward before backward, since grading a move needs the search after it) and
re-renders after every search, so a graded move appears within a couple of searches
rather than a couple of hundred seconds.

Two things are deliberately withheld until analysis finishes: **Clock Tax** and the
**Summary tab's whole-game figures**. Both describe the whole game, and a Clock Tax computed over half
the positions is not a smaller number — it is a wrong one.

## Engine settings are fixed

Depth 12, multipv 20. The narrowness thresholds were measured at exactly these
settings; changing them detaches the "narrow" badge from its evidence.

## Validation

The original evaluation used information from the move that the model
was supposed to predict. [ADR 022](../docs/decisions/022-eval-alignment-defect.md)
explains the alignment issue. The [v5 experiments](../docs/v5-experiments.md)
compare models on matched pre-move positions. The December check is pending.
