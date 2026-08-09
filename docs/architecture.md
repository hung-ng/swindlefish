# Architecture

Living document. Update when the codebase changes.

[`design.md`](design.md) holds the *rationale* — why the objective function is win
probability rather than centipawns, why Stockfish's WDL is the wrong currency, why
Maia is the opponent model. This document holds the *shape of the code*.

---

## 1. The one-paragraph version

A fitted win-probability curve converts an engine evaluation into the probability a
real player *at a given rating and clock* actually wins. `app/` is the product built
on that curve: a static browser review tool. `research/` is the Python that fitted it,
plus the scoring machinery from the project's original move-selection objective, which
[ADR 017](decisions/017-move-level-objective-closed.md) closed. That code is kept and
tested but ships in nothing.

---

## 2. Package layout

```
swindlefish/
├── README.md               what this is, how to run it
├── LICENSE                 GPL-3
├── pyproject.toml
│
├── app/                    the product — static, no backend
│   ├── package.json        owns the app; no npm workspace
│   ├── index.html · vite.config.ts · vitest.config.ts
│   ├── scripts/rendered-checks.sh
│   └── src/
│       ├── model/          coefficients, features, winprob, material bounds, clockTax
│       ├── components/     Board and the review panes
│       ├── styles/         tokens.css, styles.css
│       ├── engine/         Stockfish in a Web Worker
│       ├── lichess/ chesscom/   game sources
│       └── review/ audio/  grading, timeline, divergence
│
├── research/               the Python side
│   ├── swindlefish/
│   │   ├── engines/        UCI process wrappers
│   │   │   ├── base.py     shared UCI lifecycle
│   │   │   ├── stockfish.py eval + multi-PV candidates
│   │   │   └── maia.py     human reply distribution
│   │   ├── data/           Lichess ingestion
│   │   │   ├── stream.py   streaming .zst PGN reader
│   │   │   ├── extract.py  PGN → position records
│   │   │   ├── narrowness_sample.py  whole-game FEN sampling
│   │   │   └── schema.py   record definitions
│   │   ├── winprob/        the fitted curve
│   │   │   ├── fit.py      model fitting
│   │   │   ├── model.py    protocol + FittedWinProb
│   │   │   └── baselines.py Stockfish WDL, Lichess formula
│   │   ├── cache.py        persistent engine cache
│   │   ├── narrowness.py   fitted-k definition + checkpoint identity
│   │   ├── opponent.py     swappable reply models
│   │   ├── scoring.py      expectimax + practical score
│   │   └── delta.py        delta + clock pressure
│   ├── scripts/            one-off analyses, not library code
│   │   ├── extract_dataset.py      stream dump → positions.parquet
│   │   ├── fit_winprob.py          fit + acceptance checks
│   │   ├── generate_winprob_goldens.py  → app/src/model/goldens.json
│   │   ├── regional_calibration.py per-region calibration report
│   │   ├── extract_narrowness_sample.py  nested 100k/500k FEN sample
│   │   ├── search_narrowness.py  checkpointed depth-12/MultiPV-20 k search
│   │   ├── fit_narrowness.py  matched control/candidate gate
│   │   ├── measure_mating_material_bounds.py  independent FEN-bound audit
│   │   └── …                       gates, trap probes, sweeps, samplers
│   └── tests/              conftest.py puts research/ on sys.path
│
├── engines/                gitignored — binaries and weights
└── data/                   gitignored — dumps, fitted models, caches
```

**Why `app/` and `research/` are separate top-level trees:** they have different
languages, different gates, and different audiences. `app/` is what a chess player
runs; `research/` is what produced the coefficients it ships. The layout states that
rather than burying the product under a generic `web/`, which is how it was once
arranged.

**Why `research/scripts/` is separate from `research/swindlefish/`:** exploratory
analysis has different standards than library code. Scripts may be messy and
one-off; anything in the package is expected to have tests. Keeping the boundary
explicit stops the codebase silently becoming a pile of notebooks.

**The model crosses the boundary in one direction only.** `fit_winprob.py` writes
coefficients that are copied into `app/src/model/coefficients.ts`, and
`generate_winprob_goldens.py` writes `app/src/model/goldens.json`.
`app/src/model/winprob.test.ts` asserts the two agree across 9,408 cases, so the
TypeScript port cannot drift from the Python fit.

---

## 3. Data flow

The fit runs offline and rarely; the app runs in a browser and never sees any of it.

```
   ┌─────────────────────┐
   │  Lichess .zst dump  │   research/, offline
   └──────────┬──────────┘
              │  data/stream.py — streaming, never fully on disk
              ▼
   ┌─────────────────────┐
   │  PositionRecord[]   │   eval, clocks, ratings, ply, result
   └──────────┬──────────┘
              │  winprob/fit.py — held out by game, never by position
              ▼
   ┌─────────────────────┐
   │  fitted WP model    │   the project's core asset
   └──────────┬──────────┘
              │  copied as source + pinned by generated goldens
              ▼
   ┌─────────────────────┐
   │  coefficients.ts    │   app/, in the browser
   └──────────┬──────────┘
              │
              ▼
   ┌─────────────────────┐   ┌──────────────────────────┐
   │  winprob.ts         │ ◄─┤ Stockfish WASM: eval, k  │
   └──────────┬──────────┘   └──────────────────────────┘
              ▼
     graded review + Clock Tax
```

---

## 4. Component contracts

Signatures are indicative, not frozen.

### `data/schema.py` — `PositionRecord`

The unit of the fitting dataset. One per position, extracted from annotated
Lichess games.

| Field | Type | Notes |
|---|---|---|
| `eval_cp` | `int \| None` | centipawns, side-to-move POV. `None` when mate |
| `mate_in` | `int \| None` | signed; mutually exclusive with `eval_cp` |
| `stm_rating` | `int` | side to move |
| `opp_rating` | `int` | |
| `stm_clock` | `int` | seconds remaining |
| `opp_clock` | `int` | |
| `ply` | `int` | |
| `time_control` | `str` | base+increment, e.g. `"300+0"` |
| `result` | `float` | **from side-to-move POV**: 1.0 / 0.5 / 0.0 |

`result` is the fitting target. Storing it side-to-move-relative rather than
White-relative removes a whole class of sign errors downstream — the same
convention as `eval_cp`.

### Narrowness experiment

The fitted-`k` experiment is isolated from production and has three explicit artifact
boundaries:

1. `extract_narrowness_sample.py` streams the January fitting corpus, retains the
   lowest deterministic whole-game ranks, and replays only those games to write
   `data/narrowness_sample.parquet`. The 100k pilot is a complete-game prefix of the
   500k sample; FEN alignment is checked against the fast production extractor.
2. `search_narrowness.py` runs depth 12 / MultiPV 20 through six native Stockfish
   processes. The parent alone appends `data/narrowness_search.jsonl`; a manifest binds
   resume to the input hash, engine identity, depth, width, and +150cp hold threshold.
3. `fit_narrowness.py` fits a fourteen-feature control and a `log1p(k)` candidate on
   identical rows and the same game-level split. The 100k pilot and 500k confirmation
   have pre-registered machine-readable gates.

The experiment never writes `winprob_fit.json`, TypeScript coefficients, or goldens.
Even a passing 500k report is evidence for a later decision, not a production model
change.

`measure_mating_material_bounds.py` reuses the deterministic 100,004-position FEN
pilot for a separate same-row audit of the browser's rules-derived score clamp. It
uses python-chess's independent per-colour insufficient-material predicate, not the
TypeScript implementation. The production fitting parquet has no FEN, so this report
is explicitly not a repeat of the 0.575 held-out measurement.

### `winprob/model.py`

```python
class WinProbModel(Protocol):
    def predict(
        self,
        eval_cp: int,
        stm_rating: int,
        opp_rating: int,
        stm_clock: float,
        opp_clock: float,
        ply: int,
        time_control: str,
    ) -> float:  # P(win) + 0.5 * P(draw), side-to-move POV
        ...
```

Returning expected score directly, rather than a WDL triple, keeps it aligned
with the objective in `design.md` §2. If separate draw probability is later needed
for analysis, add a `predict_wdl` method rather than changing this return type.

`baselines.py` implements the same protocol for Stockfish WDL and the Lichess
formula, so all three are drop-in comparable. `FittedWinProb` is the fitted
implementation, loaded from `data/winprob_fit.json`.

**Fitted form** — see [ADR 001](decisions/001-winprob-model-family.md) for the family
and [ADR 018](decisions/018-curve-features-v2.md) for the current fourteen features:

    score = sigma( slope(rating, clock) * eval  +  level(clock, ratings)  +  mate terms )

Four properties are load-bearing, and each is easy to undo by accident:

- **The `level` term cannot be dropped.** The measured clock effect is *asymmetric* —
  low clock hurts the winning side far more than it helps the losing side — and a
  pure-slope logistic is symmetric about `eval = 0` by construction. The asymmetry
  features are differences between the two players, which makes a symmetric position
  exactly 0.5 by construction.
- **Mate needs its own flag.** `build_features` and `predict` take a trailing
  `is_mate`. Mate arrives as ±10000cp and clamps to ±1000, which is the same input as
  a ten-pawn deficit despite scoring very differently. Defaults to `False`, so callers
  that never see mate are unaffected.
- **The fit is constrained against inversion** (`fit.py:fit_monotone`). The curve may
  be as flat as the data says, but may never report a lost position as better than a
  won one — unconstrained, the v2 design predicted 69.6% when down ten pawns at rating
  800 with 1s.
- **Coefficients are not individually interpretable.** The clock terms correlate at
  ~0.985 and `panic` flipped sign between v1 and v2 while predictions improved
  throughout. Judge the clock effect from plotted curves, never from coefficients.

`StockfishWDL` implements Stockfish's own curve from the published `uci.cpp`
coefficients rather than by launching the engine: the WDL model is a pure function
of score and material, so a subprocess would add a dependency and a lot of latency
to reproduce twenty lines of arithmetic.

### `engines/maia.py`

```python
def reply_distribution(
    board: chess.Board,
    self_elo: int, oppo_elo: int,
    top_k: int = 10, prob_floor: float = 0.02,
) -> dict[chess.Move, float]:
```

Renormalises after flooring, so returned probabilities always sum to 1.0.

Maia's rating axis is the **weights file**: `maia-1500.pb.gz` models a 1500 player.
Three settings are load-bearing:

- **The policy head is read at a single node.** Running a real search turns Maia back
  into a strong engine and destroys the human-prediction property being read.
- **`PolicyTemperature` is 1.0**, not lc0's default 1.359, which is tuned for search
  and flattens a distribution being read as a prediction.
- **`MaiaPool` keeps one warm lc0 process per network.** Loading a network costs ~1s
  against ~300 positions/s, so a process per position would dominate everything.

**Maia has no clock axis**, and the rating-shift proxy for time pressure is real above
~2 minutes and **not real below it** ([ADR 002](decisions/002-maia-clock-proxy.md)):
under time pressure no network predicts the played move better than the one matching
the player's own rating. `scoring.py` must not assume a working clock proxy in blitz
or bullet.

### `scoring.py`

```python
def score_move(
    board, move, ctx: GameContext, *,
    engine: EvaluationEngine,
    opponent: OpponentModel,
    winprob: WinProbModel,
) -> MoveScore:
```

`MoveScore` carries the practical score, the reply distribution that produced it,
and three trap metrics — the first turned out not to measure what it claimed, and the
other two replaced it:

```text
trap_value = score(most_likely reply) − score(best reply for opponent)
trap_ev    = practical_score − score(best reply for opponent)
trap_mass  = Σ P(reply) · 1[ score(reply) − score(best reply) ≥ 0.10 ]
```

`trap_value` is a difference between two *leaf scores* and is blind to how much
probability the losing reply carries ([ADR 004](decisions/004-trap-support-not-the-cause.md)).
`trap_ev` and `trap_mass` weight it by probability and are the metrics to use
([ADR 005](decisions/005-probability-weighted-trap-metric.md)); `trap_value` is kept
only as the baseline that makes the comparison direct.

`rank_moves()` asks Stockfish for the top candidate set once, reuses those root
scores, evaluates each modelled reply at depth 1, and sorts by expected human score.
Terminal wins, losses and draws score exactly 1, 0 and 0.5 rather than passing a
forced result through the fitted centipawn curve.

### `opponent.py`

`OpponentModel` is the boundary between scoring and reply prediction:

```python
def replies(
    board: chess.Board, rating: int, clock: float, top_k: int = 20,
) -> dict[chess.Move, float]:
```

`MaiaOpponent` reads Maia's policy head and deliberately ignores clock, preserving
ADR 002's limitation. `StockfishNoise` maps multi-PV centipawn losses through a
rating- and clock-conditioned softmax, whose scramble factor is **reciprocal** in
remaining time resource, `1 + gain · (1/resource − 1)`. A linear form is bounded
above by `1 + gain` and collapses every severe scramble onto one temperature;
`SCRAMBLE_FLOOR` keeps `T` finite at zero clock.

The module's `temperature()` defaults are hand-set. The **fitted** values live in
`data/temperature_fit.json` ([ADR 006](decisions/006-fitted-temperature-and-calibration.md)),
and callers that want them load from there rather than relying on the defaults.

### `research/scripts/sample_swindles.py` — severity matching

Escapes and controls are both drawn from lost positions, but a *merely* bad position
gets saved far more often than a catastrophic one, so sampling each group
independently leaves controls systematically more severe and lets Stockfish's
evaluation separate them on its own — which made an entire gate unreadable
([ADR 003](decisions/003-practical-scoring-gate.md),
[ADR 007](decisions/007-severity-matched-controls.md)).

`match_on_severity()` pairs each escape with the nearest unused control by `eval_cp`,
one-to-one, most-severe escape first so scarce deep-losing positions claim partners
before plentiful mild ones compete for them. Pairs beyond `SEVERITY_TOLERANCE_CP`
(25cp) are rejected outright. Coarse strata were tried first and were not enough:
*within* a bucket, escapes still sat milder than controls.

Matching discards unpaired rows, so the sampler over-collects by `--oversample` (4×)
and `--limit` counts *matched pairs*. `--no-match` reproduces the old leak for
comparison.

### `delta.py`

```text
delta = PracticalScore(best practical move)
      - PracticalScore(Stockfish's top move)
```

`pressure()` retains its historical name but returns a remaining time-resource
fraction: 1 is comfortable and 0 is flagged. Future increment is credited to
numerator and denominator, so 1+1 at 20 seconds is less pressured than 1+0.

---

## 5. Key patterns

**Engines are processes, not libraries.** Both Stockfish and Maia are driven as
UCI subprocesses via `python-chess`. `engines/base.py` owns spawn, handshake,
timeout and teardown, so neither engine module reimplements process lifecycle.
This also keeps the GPL surface at arm's length (`design.md` §9).

**Everything cacheable is cached by FEN.** Position evaluation dominates runtime
and transpositions are common in shallow search. Cache key is
`(fen, engine, canonical search parameters)`, for both single-PV evaluation and
multi-PV candidate searches. The SQLite cache in `data/` survives across runs, which
matters because the same positions get re-analysed constantly as code changes.

**The win-probability model is a swappable artifact, not code.** On the Python side
fitted coefficients load from `data/` at runtime, so refitting is not a code change
and the artifact stays versioned. (The app is the deliberate exception — see §8.)

**Streaming over downloading.** Lichess monthly dumps are ~200GB uncompressed.
`data/stream.py` decompresses incrementally and yields games, so extraction runs
against a bounded working set and can stop early once enough qualifying games are
found.

**Side-to-move POV throughout.** Evaluations, results and win probabilities are
all relative to the side to move, never to White. Converted once at ingestion.

---

## 6. Dependencies

| Package | Role |
|---|---|
| `python-chess` | board representation, PGN parsing, UCI transport |
| `zstandard` | Lichess dumps are `.zst` |
| `polars` | fitting dataset — faster than pandas on this shape, good streaming |
| `numpy` / `scipy` | curve fitting |
| `scikit-learn` | logistic baseline, calibration curves |
| `pytest` | tests |
| `ruff` | lint + format |
| `TypeScript` / `React` / `Vite 8` | the app and its build toolchain; Node 20.19+ or 22.12+ |
| `Vitest 4` | model-port and component tests |
| `chessground` | interactive board rendering |

The app uses the browser's own `fetch` for the Lichess and chess.com export APIs, so
it adds no HTTP client, and there is no server dependency of any kind — the research
console and its FastAPI service were deleted when ADR 017 closed the move-level
objective.

External binaries, not Python packages: **Stockfish** (≥17), **Maia-3** (or `lc0`
plus Maia-1 weights as fallback).

---

## 7. Database schema

No application database. Two persistent stores in gitignored `data/`, plus one in the
browser:

**`eval_cache.sqlite`** — engine result cache.

```sql
CREATE TABLE eval_cache (
    fen         TEXT NOT NULL,
    engine      TEXT NOT NULL,   -- 'stockfish-17' | 'maia3-5m'
    params      TEXT NOT NULL,   -- depth/nodes/elo, canonicalised
    result      BLOB NOT NULL,   -- compact JSON for Stockfish search results
    created_at  INTEGER NOT NULL,
    PRIMARY KEY (fen, engine, params)
);
```

**`swindlefish-review` (IndexedDB)** — the browser product's engine cache, distinct
from `eval_cache.sqlite` above: it lives in the user's browser and folds the same
three key components into one string.

```
database  swindlefish-review   version 1
store     searches             key -> Candidate[]
key       "sf16-nnue/d12/mpv20/<fen without move counters>"
```

The key carries engine build and depth, so changing `SEARCH_DEPTH` orphans every entry
rather than silently mixing depths — the narrowness thresholds were measured at depth
12 / multipv 20, and an entry from another depth is not interchangeable. The FEN drops
its halfmove clock and fullmove number so transpositions and repeated openings hit.

No eviction policy: entries are small and point-looked-up. Every failure path —
absent, blocked, or over quota — degrades to `NullCacheStore`, which is exactly the
pre-cache behaviour.

**`positions.parquet`** — the extracted fitting dataset (`PositionRecord` rows).
Columnar because fitting reads a few columns across all rows.

```
game_id      Int32     groups rows for game-wise holdout — see below
eval_cp      Int32     side-to-move POV; mate clamped to ±10000
is_mate      Int8      1 when eval_cp came from a mate score
stm_rating   Int16     opp_rating Int16
stm_clock    Float32   seconds; opp_clock Float32
ply          Int16
base_seconds Int32     increment Int16   (parsed from TimeControl)
result       Float32   1.0 / 0.5 / 0.0, side-to-move POV — the fitting target
```

`game_id` exists solely so the fit can **hold out by game, never by position**.
Positions within a game share an outcome and are highly correlated; a position-wise
split puts near-duplicate rows on both sides of the boundary and inflates every
held-out metric while looking like success. `split_by_game()` enforces this and is
tested for disjointness.

**`winprob_fit.json`** — the versioned fitted artifact: coefficients, intercept,
feature names, split sizes and train/test log-loss. Coefficients live in data rather
than code so refitting is not a code change.

---

## 8. Practical Review (`app/`)

A static React app — the product, and a single npm package with no workspace. It
**never exposes candidate ranking**: ADR 017 closed the move-level objective, and the
app enforces that structurally by having no code path that ranks candidates.

Module boundaries:

- **`app/src/model/`** — the fitted curve port. `features.ts` mirrors
  `winprob/fit.py:build_features` exactly; `coefficients.ts` holds the fourteen
  fitted numbers as source; `winprob.test.ts` pins the port to generated Python
  goldens. `matingMaterial.ts` proves conservative per-colour score bounds from
  the whole FEN and `winprob.ts` applies them after the fitted sigmoid; no material
  enters the feature vector or coefficients. `clockTax.ts` is product-specific
  counterfactual logic sitting beside them; it reads the bounded curve twice with
  only the mover's clock swapped.
- **`app/src/components/Board.tsx`** — the Chessground board wrapper.
- **`app/src/styles/`** — `tokens.css` defines the custom properties `styles.css`
  consumes, so `main.tsx` must import tokens first.
- **`src/engine/`** — Stockfish WASM behind a queue (`stockfish.ts`), UCI parsing
  (`uci.ts`), the narrowness count k (`narrowness.ts`), and the persistent search
  cache (`cacheKey.ts`, `cacheStore.ts`, `idbCacheStore.ts`). `EnginePool` reads
  through a `CacheStore`; its own map holds only in-flight searches, so concurrent
  callers share one search while *remembering* one belongs to the store. Storage
  failure degrades to in-memory only.
- **`src/lichess/` and `src/chesscom/`** — export clients and PGN parsing. Lichess
  may seed `%eval`; chess.com never does, so its positions require local searches.
- **`src/session.ts`** — synchronous review-session persistence behind total
  `loadSession` / `saveSession` entry points. Callers inject the storage object
  rather than the module reading `window`, which keeps its tests in Vitest's Node
  project and lets unavailable, corrupt, throwing, or full storage degrade to a
  non-persistent session.
- **`src/review/`** — grading, verdicts, the account roll-up, and the pipeline that
  joins the engine to pure functions via an `Analyser` seam. `modelInput.ts` is the
  model boundary and `timeline.ts` the display boundary (both below); `completion.ts`
  decides when whole-game figures may be shown; `divergence.ts` names a clock or
  rating explanation only when one family dominates the contributions to `z`;
  `notable.ts`, `material.ts` and `gameMeta.ts` are the turning-point predicate,
  captured material, and picker metadata respectively. `urlState.ts` is the pure
  query-string boundary for shareable account, page, and game locations; it
  preserves unrelated host parameters while owning `site`, `user`, `page`, and
  `game`.
- **`src/audio/`** — ornamental move audio: `moveSound.ts` lazily owns and unlocks
  the Web Audio context, `useMoveSound.ts` reacts only when a different non-null ply
  is displayed. Unsupported or blocked audio always degrades to silent navigation.
- **`src/useReview.ts`** — phase state, site fetching, the engine pool, lazy review
  orchestration, cancellation guard, progress, session restore, and browser-history
  reconciliation. A shared URL automatically fetches its account when no matching
  session exists; its one-based page determines the minimum fetch window, and the
  named game opens once that list is available. Account replacement is atomic:
  `loadAccount` keeps the active identity and game list until a non-empty replacement
  fetch succeeds, so a typo or source error cannot strand the picker. Selection and
  playback are deliberately *not* here: `useReviewPlayback.ts` owns selected ply,
  navigation bounds, autoplay and keyboard shortcuts, so the asynchronous engine
  lifecycle and the synchronous view state cannot entangle. `ReviewWorkspace` passes
  the engine-run state into that hook as a lock: while `progress` is non-null every
  move-changing entry point is inert and playback stays at the initial position.
  This gate deliberately does not use `isReviewComplete`, whose narrower contract is
  only that every reviewed-player move has an honest grade.
- **`src/App.tsx` and the entry components** — `App` owns only the presentation state
  between `LandingPage`, `GamePicker`, and `ReviewWorkspace`. First visits open the
  explanatory landing page; a restored/shared account opens the picker. `view=home`
  makes the landing page addressable without discarding cached games, and normal
  history entries make browser Back restore the previous view. `AccountForm` keeps
  draft identity separate from the active account and delegates the two supported
  sources to the keyboard navigable `SitePicker`. `GamePicker` reveals that shared
  form only under `Change player` once games exist.
- **`src/components/`** — the review view, a fixed desktop workspace at 1280×720 and wider
  (`ReviewWorkspace` over `GameToolbar`, `PlayerStrip`, `EvaluationRail`,
  `BoardPane`, `MoveTransport`, and a tabbed `ReviewRail` of Moves / Summary).
  `PickerFooter` owns the game list's three-part pager and separates source
  freshness from navigation; its forward control becomes `Load 30 more` at the
  fetched boundary rather than adding an unrelated fourth button.
  `MoveInsight` opens the selected move's before/after figures as an anchored
  overlay rather than inline, so the score never shifts. `DivergenceBar.ts` is pure
  helpers only — `engineBarScore`, `decidedScore`, `disagreementNote` — its
  component retired with the stacked report. `ScoreTimeline` keeps one button per
  labelled point for pointer and assistive-technology access, but uses roving
  `tabIndex` plus Left/Right/Home/End movement so even a 200-ply game contributes
  one Tab stop rather than 200. During the engine lock the score and trajectory stay
  visible but their controls leave the tab order; an adjacent note explains when
  review will unlock. `CapturedPieceGlyph` is a separate, monochrome vector set for
  the player-strip material ledger: it renders one tightly overlapped glyph per
  missing piece on a separate line beneath the player's identity, while
  `material.ts` remains the source of counts and advantage.

**The app never claims the viewer played the game.** Mover labels come from the
parsed player name and the delta is a neutral `Score change`, because reviewing
someone else's game is a normal use.

**The evaluation bar is stated for the position the board is showing** — the state
*after* the selected move, read from the frame's `scoreAfter` / `engineAfter`.
Reading `ReviewedPosition.input` instead is what once left the bar a move behind the
board, and it is an easy mistake because that value is a perfectly valid score, just
of the previous position.

**Both ends of the game are stated, not evaluated.** The initial position reads an
even 50/50 rather than "—": the start is not unknown. At the final ply
`buildTimeline` substitutes `decidedScore` into both readings, so rail and sparkline
agree — 100/0 on a checkmate or timeout, 50/50 on a stalemate or draw. **A
resignation deliberately keeps its evaluation**, because the position it was given up
in is the evidence behind the "resigned while still playable" verdict
(`PLAYABLE_ON_RESIGNATION`), and a bar snapped to zero would contradict the sentence
printed beneath it.

**Nullable source data and the model boundary.** `ParsedGame` carries
`whiteRating`, `blackRating`, `timeControl`, `initialClock`, and `increment` as
nullable: a game with no Elo header must stay distinguishable from a real 1500 game
all the way to the view, which renders "Unknown". Calculation still needs numbers,
so the fallbacks live in `review/modelInput.ts` — `toModelInput` fills them field by
field at the model boundary, preferring the game's own starting clock over the flat
180s. `gameClockTax` returns zero for a game with no known starting clock rather
than taxing against an invented reference. A valid bare numeric `TimeControl`
(for example chess.com's `180`) is a known zero-increment clock; only an absent or
unparseable control leaves `increment` null.

**How the game ended.** `ParsedGame.ending` classifies decisive finishes as
`checkmate` / `timeout` / `resignation`, and draws as `stalemate` /
`insufficient-material` / `repetition` / `fifty-move` / `agreement` / generic
`draw`. The **board is asked first** — a terminal position or repeated history is
stronger evidence than a vague `Termination` header — and only what the board
cannot show is read from the header. An unexplained draw stays generic rather than
being guessed. Any other decisive finish falls back to `resignation`, the
conservative reading, since that is the one ending whose evaluation is preserved
rather than overwritten.

**State indexing.** State `i` is the position *after* move `i`; state 0 is the
initial position. `analyses` therefore covers `positions.length + 1` states — the
extra entry is the position the final move produced, without which the last ply has
no successor to be graded against. Lichess writes `%eval` from White's point of view
at the state its move produced, so `stateEval` converts using the side to move *at
that state*, which is the opposite of the mover who produced it.

A checkmated terminal state is the deliberate exception to ordinary cached search
handling. Stockfish returns an empty candidate list because there are no legal moves;
interpreting `bestEval([])` as neutral would charge the mating player a large fake
loss and label mate as a throw. `assembleReview` therefore supplies `-MATE_CP` for
the side to move at a terminal checkmate. The mating move consequently grades as
zero cost, while `buildTimeline` still states the final 100/0 result for both bars.

Each production `PracticalInput` also carries its pre-move FEN and the colour whose
score it describes. `gradeMove` receives the post-move FEN separately and uses it for
the after-score while retaining the mover's colour. This distinction is load-bearing:
the active colour flips after every move, while a capture or promotion can change the
rules-derived score interval at the same boundary.

`GradedMove` therefore returns `scoreBefore` and `scoreAfter` alongside `cost`, and
consumers read those rather than re-deriving the after-score as `scoreBefore - cost`.
That subtraction is lossy: `cost` is floored at zero, so a move that *raises* the
score — a capture that removes the opponent's last mating material, bounding the
mover up to 0.5 — reconstructs back to the unbounded pre-move number and can render
as an advantage for the side that cannot win. The bound is not idempotent under
subtraction, which is the same reason it lives inside `practicalScore` (ADR 021).

**The unified timeline, and its two coexisting conventions.** `buildTimeline`
produces one display-ready `MoveFrame[]`: every ply of the game with review data
attached where it exists, so components never merge PGN and review data themselves.
Rows exist as soon as the PGN parses and never reorder as grades arrive.

Two conventions live on each row and **must not be mixed** — practical score is
always the *reviewed player's* perspective, including on opponent moves, while cost
is always the *mover's*. An opponent's blunder therefore raises
`scoreBefore`/`scoreAfter` while its `cost` is charged to them. The engine reading
is carried the same way as `engineBefore`/`engineAfter`, so the two methods compare
without either side re-normalizing; its after-value comes from
`ReviewedPosition.afterEvalCp`, which is in the *opponent's* side-to-move view and
negated on the way into the frame.

`NarrownessState` distinguishes `known` / `pending` / `unavailable` /
`inapplicable`, because an opponent move's absent `k` is permanent rather than
analysis still arriving. `wasNarrowWin` carries `isNarrow`'s winning-position
requirement to the view, since `k` alone is 0 in any position nobody is winning.

**Why coefficients are committed as TypeScript.** `/data/` is gitignored, so
`data/winprob_fit.json` is unavailable in a fresh clone and the app must build
without it. The fourteen numbers are committed once in
`app/src/model/coefficients.ts` and pinned to the Python implementation by goldens
from `research/scripts/generate_winprob_goldens.py` (9,408 cases), so a refit
changes one file.

**Why clock tax is a counterfactual, not a residual.** It was first drafted as points
lost where the two bars disagree. That conflates clock pressure with the worse moves
it causes — the evaluation has already absorbed those, so a residual double-counts.
The implemented quantity holds eval and both ratings fixed and varies only the mover's
clock, which neutralises the clock while leaving everything else as it was played.

**Why narrowness stays out of the probability.** The curve has no difficulty term, so
two positions at +400 with identical clocks score identically whether one move holds
the win or fifteen — a gap measured at a 28.4% throw rate against 1.4%. Folding an
unfitted discount into a calibrated score would trade the project's one differentiator
for a guess, so `k` is shown separately in the move table and game panel and never
beside the readings, until a fitted throw model exists. Amber (`--narrow`) is reserved
for these markers.

**Why both players are graded but only one is reported on.** `assembleReview` grades
every ply. This costs no analysis time — the opponent's evaluations were already
computed as the "after" side of the reviewed player's moves and previously discarded.
Narrowness stays reviewed-player-only because only their plies are searched at
multipv 20; `lazy.test.ts` pins both the search count and the multipv of every ply so
that guarantee cannot erode. Whole-game reporting filters on `isReviewedPlayer`, so
the product stays one player's review rather than a symmetric report card.

---

## 9. Open architectural questions

**Mate scores in the curve.** `eval_cp` is undefined at mate. Clamping to ±10000 and
carrying an `is_mate` flag works, but whether mate positions should be excluded from
the fit or modelled separately is unresolved.

**Accessibility.** No screen-reader or keyboard-navigation audit has been done, and
the rendered-layout script cannot establish one.

Questions that were open and are now closed — the curve's model family, Maia's
missing clock axis, and expectimax beyond depth 1 — are recorded in
[`decisions/`](decisions/) rather than here.
