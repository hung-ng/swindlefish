# Architecture

## 1. Game review and research

The [browser app](../app/) grades moves from finished games. It combines
Stockfish's evaluation with ratings and clocks to estimate a player's
expected score. The [Python tools](../research/) fit and test the models.

The [original design](design.md) proposed ranking possible moves.
[ADR 017](decisions/017-move-level-objective-closed.md) ended that work.
[ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md) reopened
the question after a ranking error. The app does not recommend moves.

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
│   ├── bench/              offline replays of the app's review and scoring code
│   └── src/
│       ├── model/          coefficients, features, winprob, material bounds, clockTax
│       ├── components/     Board and the review panes
│       ├── styles/         shared tokens and styles by screen
│       ├── engine/         Stockfish in a Web Worker
│       ├── lichess/ chesscom/   game sources
│       └── review/ audio/  classification, timeline, moments, scratch analysis
│
├── research/               the Python side
│   ├── swindlefish/
│   │   ├── engines/        UCI process wrappers
│   │   │   ├── base.py     shared UCI lifecycle
│   │   │   ├── stockfish.py eval + multi-PV candidates with full PVs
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
│   │   ├── brilliant.py    preregistered Brilliant audit + gate report
│   │   ├── opening_selection.py opening inputs and candidate selection
│   │   ├── opening_stats.py paired differences and confidence intervals
│   │   ├── opponent.py     swappable reply models
│   │   ├── scoring.py      expectimax + practical score
│   │   ├── validation.py   compare move rankings on the same positions
│   │   └── delta.py        delta + clock pressure
│   ├── scripts/            study commands and reports
│   │   ├── move_selection/         original move rankings, reply models and traps
│   │   ├── openings/               opening calibration and full-game comparisons
│   │   ├── followups/              November search, forecast and transfer studies
│   │   ├── narrowness/             position sampling, search, fitting and entropy
│   │   ├── extract_moves.py        moves for reply models and the product check
│   │   ├── extract_dataset.py      stream dump → positions.parquet
│   │   ├── fit_winprob.py          fit + acceptance checks
│   │   ├── generate_winprob_goldens.py  → app/src/model/fixtures/goldens.json
│   │   ├── regional_calibration.py per-region calibration report
│   │   ├── measure_mating_material_bounds.py  independent FEN-bound audit
│   │   ├── audit_brilliant_labels.py  fixed July corpus audit + TS gate
│   │   └── …                       grading, model comparisons and replays
│   └── tests/              pytest import paths live in pyproject.toml
│       └── move_selection/         tests for the move-selection studies
│
├── engines/                gitignored — binaries and weights
└── data/                   gitignored — dumps, fitted models, caches
```

The [opening study](openings.md) builds the app's v6.1 modules under
`data/openings/`. Python sends opening moves, ratings, clocks and
sampling flags to Node, then joins the results after scoring. Separate
full-game replays check that the shortcut gives the same live forecasts.
The opening fits stay out of the public app and move grading.
[`opening_selection.py`](../research/swindlefish/opening_selection.py)
checks the original inputs and repeats the selection rule. The
[verification command](opening-tactics.md#reproduction) runs without
loading the training and replay scripts.

The [move-selection studies](../research/scripts/move_selection/)
and the [product check](../research/scripts/run_product_gate.py)
use the same [move extractor](../research/scripts/extract_moves.py).

The [opening scripts](../research/scripts/openings/) choose samples and
forecasts. They use
[`opening_stats.py`](../research/swindlefish/opening_stats.py) to group
rematches and estimate paired differences by turn or by game. You can
import those functions without loading a report script.

The [November follow-ups](../research/scripts/followups/) include the
search budget and endgame studies. Shared commands and scripts whose
paths appear in frozen study records stay in `research/scripts/`.
Run each command from the repository root with the environment in its
[reproduction guide](README.md). [Pytest](../pyproject.toml) also puts
the opening and follow-up directories on the import path so each script
can load its siblings as it would on the command line.

**The model crosses the boundary in one direction only.** `fit_winprob.py` writes
coefficients that are copied into `app/src/model/coefficients.ts`, and
`generate_winprob_goldens.py` writes `app/src/model/fixtures/goldens.json`.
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
   │  PositionRecord[]   │   aligned eval, pre-move clocks, ratings, ply, result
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
     progressive classifications, moments, and completed-game story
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
| `termination` | `str` | accepted values are `Normal` and `Time forfeit` |
| `fen` | `str \| None` | pre-move FEN in opt-in replay mode |
| `move_uci` | `str \| None` | played move in opt-in replay mode |

`result` is the fitting target. Storing it side-to-move-relative rather than
White-relative removes a whole class of sign errors downstream — the same
convention as `eval_cp`.

`extract_positions` keeps a regex fast path for the fitting dataset. Lichess writes
an eval and clock after each move, so a record before move N uses the previous
comment's eval and the clocks carried into move N. The initial position has no prior
eval and is skipped; a move whose comment lacks an eval drops the next record only.
Games with a BOT title or a termination other than `Normal` or `Time forfeit` are
skipped, as are games with no `[%eval]` at all, before any parsing. Passing
`include_fen=True` replays the mainline with python-chess and fills the FEN and UCI
fields; every other field matches the fast path.

`extract_dataset.py` writes `termination` and `schema_version` on every row, and
`fen` and `move_uci` only with `--include-fen`. Version 2 is the decision-time
alignment above. A file without the column is version 1, whose evals were taken
after the move being played ([ADR 022](decisions/022-eval-alignment-defect.md)).
`data/positions.parquet`, which the shipped curve was fitted on, is version 1.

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

The Brilliant-label audit has the same evidence boundary. `brilliant.py` owns its
fixed thresholds and pass/fail report, while `audit_brilliant_labels.py` samples
the lowest fixed-seed whole-game ranks across a fixed 4,000,000-eligible-ply window
of the held-out July 2025 corpus, reproduces the product's depth 12 / MultiPV 20
evidence, and validates a deterministic flagged sample at depth 18. This offline
audit is pinned to a native Stockfish 18 binary: the UCI-reported identity is probed
and recorded, and every position search begins with `ucinewgame`. The first audit's
prefix-only sampler and reused engine state invalidated its result, so
`brilliantGate.ts` keeps Brilliant hidden until this corrected protocol is rerun.
The script records the frequency and precision outcomes whether they pass or fail
and writes only the small TypeScript visibility gate; it never refits the practical
score or edits its coefficients and goldens.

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

`StockfishWDL` preserves the project's historical comparison with material
fixed at 58. That calculation passes centipawns directly into a material
curve. [Stockfish 16](https://github.com/official-stockfish/Stockfish/blob/sf_16/src/uci.cpp#L200-L224)
uses its internal evaluation scale and the position's ply. The grading
study reports both the historical comparator and a separate Stockfish 16
estimate reconstructed from the reported centipawns with python-chess.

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

The [ranking studies](../research/swindlefish/validation.py) use
`ScoringPosition` to keep each board, its clocks and the engine's original
candidate order together. The [temperature sweep](../research/scripts/move_selection/temperature_sweep.py)
and [trap study](../research/scripts/move_selection/trap_support.py) call `rank_candidates()`
on the same list when they vary the reply distribution or width. The
[shared command options](../research/scripts/move_selection/scoring_study.py) apply the
sample limit to each group separately.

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

### Severity matching

Escapes and controls are both drawn from lost positions, but a *merely* bad position
gets saved far more often than a catastrophic one, so sampling each group
independently leaves controls systematically more severe and lets Stockfish's
evaluation separate them on its own — which made an entire gate unreadable
([ADR 003](decisions/003-practical-scoring-gate.md),
[ADR 007](decisions/007-severity-matched-controls.md)).

The [sampler](../research/scripts/move_selection/sample_swindles.py) calls
`match_on_severity()` to pair each escape with the nearest unused control by `eval_cp`,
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
reported engine identity, timeout and teardown, so neither engine module
reimplements process lifecycle. Stockfish searches reset UCI game state before
each position; their versioned cache-operation names keep those deterministic
results separate from legacy rows produced with shared transposition-table state.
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
objective (now under review, [ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md)).

External binaries, not Python packages: **Stockfish** (≥17 for general research;
Stockfish 18 exactly for the Brilliant audit), **Maia-3** (or `lc0` plus Maia-1
weights as fallback). The browser is a separate runtime and ships the npm
Stockfish 16 WASM build; the native Stockfish 18 binary is never downloaded into
or executed by the static app.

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
database  swindlefish-review   version 3
store     searches             search key -> Candidate[] (each candidate retains its PV)
key       "sf16-classical/d12/schema3/t1/mpv20/<first five FEN fields>"
```

The key carries engine build and depth, so changing `SEARCH_DEPTH` orphans every entry
rather than silently mixing depths — the narrowness thresholds were measured at depth
12 / multipv 20, and an entry from another depth is not interchangeable. The key drops
the fullmove number. It keeps the halfmove clock because Stockfish uses it to score
positions even well before a fifty-move draw. Old four-field keys never match a
search with the new five-field key. The thread count separates single-thread
trial results from threaded searches in a cross-origin isolated browser.

Version 3 retains only reusable engine evidence. Its upgrade deletes the abandoned
`variations` object store from version 2; user-created lines are deliberately
session-only and are never written to IndexedDB. No eviction policy: search entries
are small and point-looked-up. Engine-cache failures degrade to `NullCacheStore`.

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
never presents a practical-move ranking or recommendation: ADR 017 closed that
objective, a closure now under review ([ADR 024](decisions/024-divergence-flag-read-maia-not-stockfish.md)). Stockfish's fixed candidate set is evidence for Best, narrowness,
Brilliant, and hypothetical-line evaluation; the calibrated curve only reinterprets
the resulting positions.

Module boundaries:

- **`app/src/model/`** — the fitted curve port. `features.ts` mirrors
  `winprob/fit.py:build_features` exactly; `coefficients.ts` holds the fourteen
  fitted numbers as source; `winprob.test.ts` pins the port to generated Python
  goldens. `matingMaterial.ts` proves conservative per-colour score bounds from
  the whole FEN. The published v2 curve uses material only for those bounds.
  V4 and later models also read the piece counts and recent changes in
  material. `clockTax.ts` is product-specific
  counterfactual logic sitting beside them; it reads the bounded curve twice with
  only the mover's clock swapped.
- **`app/src/components/Board.tsx`** — the controlled Chessground board wrapper.
  Chess.js is the sole legality authority; Chessground receives legal destinations
  and reports completed moves. Pointer and focusable arrow-key square selection feed
  the same move request; promotion pauses for an explicit keyboard-operable piece
  choice before a scratch move is appended. Chessground binds pointer input only at
  construction, so crossing the analysis lock boundary recreates its instance while
  ordinary position and annotation changes update the existing instance.
- [`main.tsx`](../app/src/main.tsx) loads the shared design tokens first.
  [`styles.css`](../app/src/styles/styles.css) sets the order for board sizing,
  the landing page and game picker, the board, the review workspace, the move
  table and the insight panel.
- **`src/engine/`** — Stockfish WASM behind a queue (`stockfish.ts`), full-PV UCI
  parsing (`uci.ts`), the narrowness count k (`narrowness.ts`), priority leasing
  (`priorityLeasePool.ts`), and the persistent search cache (`cacheKey.ts`,
  `cacheStore.ts`, `idbCacheStore.ts`). `EnginePool` reads through a `CacheStore`;
  its own map holds only in-flight searches, so concurrent callers share one search
  while *remembering* one belongs to the store. Scheduling is non-preemptive:
  running searches finish, then an interactive scratch-line search takes the next
  released worker before queued background review, with FIFO order inside each
  priority. Storage failure degrades to in-memory only.
- **`src/lichess/` and `src/chesscom/`** — export clients and PGN parsing. Lichess
  may seed `%eval`; chess.com never does, so its positions require local searches.
- **`src/session.ts`** — synchronous review-session persistence behind total
  `loadSession` / `saveSession` entry points. Callers inject the storage object
  rather than the module reading `window`, which keeps its tests in Vitest's Node
  project and lets unavailable, corrupt, throwing, or full storage degrade to a
  non-persistent session.
- **`src/review/`** — grading, classification, verdicts, moments, scratch analysis,
  and
  the pipeline that joins the engine to pure functions via an `Analyser` seam.
  `modelInput.ts` is the model boundary and `timeline.ts` the immutable historical
  display boundary. `classification.ts` applies one primary label in the fixed
  Brilliant → Great Find → Best → cost-band precedence; `brilliantGate.ts` hides
  Brilliant unless both preregistered research gates pass. `moments.ts` and
  `gameSummary.ts` are pure derivations over completed review data.
  `scratchLine.ts` pairs a disposable linear line into White/Black rows, and
  `scratchEvaluation.ts` freezes both clocks at its historical origin while ply
  and board state advance. `completion.ts` decides when whole-game figures may be
  shown; `divergence.ts` names a clock or rating explanation only when one family
  dominates the contributions to `z`; `notable.ts`, `material.ts` and `gameMeta.ts`
  are the turning-point predicate, captured material, and picker metadata
  respectively. `urlState.ts` is the pure query-string boundary for shareable
  account, page, and game locations; it preserves unrelated host parameters while
  owning `site`, `user`, `page`, and `game`.
- **`src/audio/`** — ornamental move audio: `moveSound.ts` lazily owns and unlocks
  the Web Audio context, `useMoveSound.ts` reacts only when a different non-null
  historical or scratch position identity is displayed. Unsupported or blocked
  audio always degrades to silent navigation.
- [`useReview.ts`](../app/src/useReview.ts) restores the session and keeps the
  picker and browser history in sync. A shared URL requests enough games to
  cover its page, then opens the named game. `AccountForm` keeps edits local.
  Only the latest request can replace the active account and its games, and
  only when it returns a nonempty list.
- [`useGameAnalysis.ts`](../app/src/useGameAnalysis.ts) shares the engine pool
  and cache between game reviews and scratch positions. Only the current
  review can publish grades, progress or engine errors. Refreshing the picker
  in the background leaves the board open.
- [`useReviewPlayback.ts`](../app/src/useReviewPlayback.ts) owns the selected
  ply, navigation bounds and autoplay. `useMoveNavigationShortcuts.ts` routes
  keyboard shortcuts to the recorded game or the open scratch line.
  While the engine reports progress, playback returns to the initial
  position, stops autoplay, and rejects every move-changing action. The score and
  progress remain visible, but move rows, transport, moment jumps, shortcuts, and
  scratch-board entry stay disabled until the complete engine run ends.
  `isReviewComplete` has the narrower contract that every reviewed-player move has
  a classification and completed candidate/narrowness evidence. `ReviewRail` adds
  the completed engine run and a practical/engine value for every arc point before
  deriving any whole-game summary.
- **`src/useScratchAnalysis.ts`** — owns one linear, session-only exploration from
  the selected historical ply: legal board moves, promotion choice, destructive
  selection, frozen-origin evaluation, retry, and sequenced live announcements. A
  manual move matching the next recorded move advances historical playback; only
  the first deviation opens exploration. Back removes the latest exploration move,
  selecting an earlier one removes everything after it, and removing the final move
  returns to the immutable anchor. Forward transport stays disabled until the line
  is gone. Selecting history, returning to the game, opening another game, or
  reloading also discards the line. Scratch state contains no save name, tree,
  text-entry path, or persistence boundary.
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
  `BoardPane`, `MoveTransport`, and a tabbed `ReviewRail` of Moments / Moves / Game).
  `PickerFooter` owns the game list's three-part pager and separates source
  freshness from navigation; its forward control becomes `Load 30 more` at the
  fetched boundary rather than adding an unrelated fourth button.
  `MoveTable` and `ScratchMoveTable` both use familiar move-number / White / Black
  rows. The scratch score is inserted directly after its immutable historical
  anchor with a subordinate blue treatment; a game-start line precedes move one.
  While exploration is active, a persistent action below the scrolling score
  replaces the unrelated notable-move navigator, so Return to game cannot scroll
  away even when the disposable line is long. The stacked mobile rail is capped
  to one viewport during exploration so the score, rather than that action,
  becomes the scrolling surface.
  `MoveInsight` opens the selected move's before/after figures as an anchored
  overlay so the score stays in place. `DivergenceBar.ts` supplies
  `engineBarScore` and `decidedScore` for the timeline. `EvaluationRail`
  plots both readings beside the board and `EvaluationReadings` labels them
  below it. `GameArc` plots the two scores over the full game.
  Its clock strip renders missing samples as an explicit hatched unknown, never
  as zero time remaining.
  `MomentsPanel` is a capped chronological navigator, not a duplicate move list;
  `GamePanel` shows the arc and move counts from `completedGameSummary`
  once the review finishes. The separate `accountReport` helper aggregates
  multiple games and runs independently of the review screen.
  `CapturedPieceGlyph` is a separate, monochrome vector set for
  the player-strip material ledger: it renders one tightly overlapped glyph per
  missing piece on a separate line beneath the player's identity, while
  `material.ts` remains the source of counts and advantage.

**The app never claims the viewer played the game.** Mover labels come from the
parsed player name. The detail panel labels the loss as `Move cost` because reviewing
someone else's game is a normal use.

**The evaluation bar is stated for the position the board is showing** — the state
*after* the selected move, read from the frame's `scoreAfter` / `engineAfter`.
Reading `ReviewedPosition.input` instead is what once left the bar a move behind the
board, and it is an easy mistake because that value is a perfectly valid score, just
of the previous position.

For grading, checkmate settles the last move at one point for the mover.
Stalemate, insufficient material, repetition and the fifty-move rule settle
it at half a point. Resignations, agreements and timeouts leave the last
board playable, so its move cost still uses a forecast.

**The opening and the result.** V2 through v4 show 50/50 at the start.
The experimental outcome models use a fitted opening score based on
ratings and time control when it is available. At the final ply
`buildTimeline` substitutes `decidedScore` into both readings, so the practical and
engine figures agree — 100/0 on a checkmate or timeout, 50/50 on a stalemate or draw. **A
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
180s. The Game tab skips the clock comparison when the starting clock is
unknown or the trace is incomplete. The multi-game report excludes those
games from its clock average. A valid bare numeric `TimeControl`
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

**Move annotation has one sparse contract.** `classification.ts:annotationFor`
maps Brilliant `!!`, Great `!`, Best `★`, Inaccuracy `?!`, Mistake `?`, and Blunder
`??`; Good is intentionally unmarked. The same glyph appears after SAN and on the
move's destination square. Positive glyphs use interactive blue, negative glyphs
use danger red, and amber stays exclusive to narrowness. Brilliant remains hidden
until the preregistered corrected audit gate is valid.

**The game line and hypothetical analysis never share mutation or persistence.**
`MoveFrame[]` is the immutable game timeline. `useScratchAnalysis` holds at most one
linear `ScratchMove[]`, anchored to the displayed historical position, and renders
it in the same two-column score convention. It disappears on history selection,
return, game change, or reload; identical positions can still reuse the independent
engine-search cache.

**Interaction and whole-game reporting use separate completion gates.** While the
background review is running, the parsed score and progress remain visible but the
board stays at the initial position and every move-changing path is locked. Once the
engine run ends, historical navigation and scratch analysis unlock. The Game tab's
arc, quality counts, key moments, and clock account use the stricter gate: they are
derived only after `isReviewComplete`, the engine run has ended, and every arc point
has both practical and engine evidence; a partial total is a wrong total, not an
estimate.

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
for a guess, so `k` appears only in the selected move detail when the position was
actually narrow, and never enters the readings. Amber (`--narrow`) is reserved for
this evidence. The UI change alters no fitted coefficient or generated golden.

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

**Accessibility verification.** Keyboard, focus, live-region, and landmark behaviour
is covered by component tests. `rendered-checks.sh` complements those semantic
checks with fixed-viewport layout checks. Rendered checks do not replace
assistive-technology testing.

Questions that were open and are now closed — the curve's model family, Maia's
missing clock axis, and expectimax beyond depth 1 — are recorded in
[`decisions/`](decisions/) rather than here.
