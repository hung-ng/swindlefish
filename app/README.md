# Swindlefish Practical Review

A client-side review tool: paste a Lichess or chess.com username, and it re-reads
your recent games with an evaluation calibrated to *humans* — your rating, both
clocks — instead of to perfect play.

## What it claims, and what it does not

It **reinterprets** the engine's evaluation. It never fights it, and it never
recommends a move — the move-level objective was closed after two failed
pre-registered gates, and nothing here reopens it.
The closure behind that rests on ADR 017, now under review ([ADR 024](../docs/decisions/024-divergence-flag-read-maia-not-stockfish.md)); the app still recommends no move.

The two readings render on one track rather than one replacing the other, because
the disagreement between them is the product. That disagreement was measured at
≥10pp in 17.7% of positions **held out by game**, rising to 65.5%
when the mover has under ten seconds, and showed the fitted curve is the more
accurate of the two there (log-loss 0.581 against 1.017). The §7 gate later
reproduced the effect **off-corpus** on a month used nowhere in fitting: 18.1%
disagreement, 0.5916 against 1.2754.

**Narrowness (k) is not in the probability.** The curve sees eval, ratings and
clocks; it cannot see whether one move holds the win or fifteen. That gap is real
— 28.4% throw rate at k=1 against 1.4% at k≥12, held out by game — so k is shown
separately and used in annotations, never blended into the number. Folding an
unfitted discount into a calibrated score would trade this project's one
differentiator for a guess.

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
`you`, and the overlay reports a neutral score change. Audio failure is silent and
never blocks navigation.

## The two numbers

The account report carries two figures because the product has two axes and only
one of them lives inside the fitted curve:

- **Clock Tax** (headline) — the same curve read twice per position, once at your
  actual clock and once at the clock you started with, with evaluation and both
  ratings held fixed. This is a counterfactual, deliberately *not* the residual
  between the two bars: a player low on time also plays worse moves, and the
  evaluation has already absorbed that, so a residual would count it twice.
- **Thrown narrow wins** — winning positions with k ≤ 3 where the win was lost.
  A straight count; no model involved.

The Summary tab leads with these figures and one plain-language line. The full
Clock Tax counterfactual and its calibration caveat remain available behind
**How this is measured** rather than occupying the default view.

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

## The pre-registered gate has passed

A three-part gate was pre-registered on a fresh Lichess month before it ran. It was
run on 2026-08-04 against Lichess 2025-06 — a month used nowhere in fitting — over
4,000,032 positions, and **all three criteria passed**: calibration off-corpus
2.06pp against its own 3pp bar; in the 18.1% disagreement region, fitted log-loss
0.5916 against Lichess's 1.2754; and a narrowness gradient of 11.62× against a 5×
bar.

Passing it is what permits the accuracy claims to be made publicly. **The interface
still makes none** — it shows readings and does not argue for itself.

Two limits on how these numbers may be used. The margin above is
month-dependent — the held-out-by-game split read 0.581 against 1.017 — so
"fitted wins" is the durable claim rather than any particular gap. And the
absolute narrow throw rates measured during the gate are **not publishable**:
`gate_moves.parquet` oversamples scrambles by construction, so only the gradient
is the finding.
