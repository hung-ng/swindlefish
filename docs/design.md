# swindlefish

An engine that plays against **humans**, not against perfect play.

> **Historical document — superseded in part.** This is the original design, kept
> as written because the ADRs cite its sections by number. Its §3 move-selection
> framing did not survive measurement: two pre-registered gates failed and
> [ADR 017](decisions/017-move-level-objective-closed.md) closed that objective.
> swindlefish reinterprets an evaluation; it never recommends a move. The §4 time
> model did survive, and is what the shipped curve is built on.
>
> Three further sections are historical rather than current. §5's architecture
> describes a Python CLI; the product is now a static browser app with no backend
> — see [`architecture.md`](architecture.md). §10's monetization plan is
> hypothetical and was written against a validation gate that then failed; nothing
> in it was acted on. §11's "immediate next steps" are all long since done or
> abandoned.
>
> Read this for where the project started, [`research-closure.md`](research-closure.md)
> for the arc in full, and the ADRs for individual decisions.

---

## 1. Problem statement

Every mainstream chess engine answers one question:

> What is the outcome of this position with perfect play from both sides?

That is the wrong question for a human being. A 1200-rated player with 45 seconds
on the clock is not facing perfect play. They are facing another 1200-rated player
with 45 seconds on the clock.

The gap between those two questions is where practical chess lives, and no
mainstream tool measures it.

### The concrete failure

You are down a rook. Stockfish says:

- Move A: `-6.5` — most resilient, "best move"
- Move B: `-8.0` — marked **blunder** in game review

But move B sets a trap that a 1200 walks into roughly 40% of the time. If they
don't fall for it, you were losing anyway.

**Both positions convert to a loss at nearly the same rate against a human.** The
centipawn difference between `-6.5` and `-8.0` is real to an engine and almost
meaningless to a person. Game review calls move B a mistake. Move B was the only
chance.

The downside of a "blunder" in an already-lost position is near zero. Centipawn
evaluation cannot see this, because it treats every point of eval as equally
valuable regardless of where you are on the curve.

### What this project is not

Not a stronger engine. Stockfish is stronger than anything built here and that is
fine — strength against perfect play is a solved problem and an irrelevant one for
club players. This is a different objective function applied on top of existing
engines.

---

## 2. Core objective

For every position, maximize expected score against **this** opponent on **this**
clock:

```
maximize:  P(win) + 0.5 × P(draw)
```

Not centipawns. Win probability, against a modeled human.

### The scoring function

```
score(move) = Σ_replies  P(reply | Maia, opp_rating, opp_clock)
                       × WinProb(position_after_reply, my_rating, my_clock)
```

Read: for each candidate move, look at every reply the opponent might actually
play, weight it by how likely a human of their rating is to play it, and average
the resulting win probability. Pick the move with the highest average.

Two subtleties that matter:

- `WinProb` should **not** assume perfect play from us afterward. It should account
  for our own future error rate. Assuming we play perfectly from the resulting
  position reintroduces exactly the bias we are trying to remove. This is why
  `WinProb` cannot be Stockfish's WDL output — that curve assumes *engine* play by
  both sides. It must be fit from human games instead (§5).
- The recursion is a shallow **expectimax**: opponent nodes are probability
  distributions (expectation), our nodes are a max. Realistically 2–3 ply before
  the branching factor makes it unusable.

### One objective, no modes

An early instinct is to build "swindle mode" for losing positions and "safe mode"
for winning ones. **This is unnecessary.** The correct behavior in both cases falls
out of the single objective above, because of the shape of the eval → win
probability curve.

That curve is S-shaped and saturating:

```
WP
1.0 |                                    ────────────
    |                              ─────
0.5 |                        ─────
    |                  ─────
0.0 |────────────────
    +----------------------------------------------
      -6      -3       0       +3      +6      eval
```

- **Near 0.00** the curve is steep. Small eval changes move win probability a lot.
  Risk is expensive. The optimizer plays solidly.
- **Out near ±6** the curve is flat. Large eval changes barely move win
  probability. Risk is nearly free. The optimizer takes wild swings.

So when losing, `-6.5 → -8.0` costs almost no real win probability, and any
nonzero trap probability is worth taking. When winning at `+5`, baseline win
probability is already ~95%, and a trap risking a drop to `+1` sacrifices ~30
points of win probability to gain 3. Terrible trade, correctly rejected.

**No rule encodes this. It is what expected-value maximization does once the
currency is win probability instead of centipawns.**

### The interesting cases in winning positions

The behavior is not simply "play safe when ahead." Three cases where it gets
non-obvious:

**Won but hard to convert.** `+4` requiring 20 accurate moves, 30 seconds left. A
line that is `+2.5` but trivially simple may be practically better. This is
trading objective eval for reduced *self*-blunder risk — the mirror image of a
swindle. Note this requires modeling **our own** error rate, a genuinely different
input than the losing case needs.

**Winning but drawish if imprecise.** Up a piece in an opposite-colored-bishop
endgame. The "safe" line is a fortress draw; the sharp line is `+3` but demands
precision. Here the *riskier* line is correct despite being ahead.

**Time-pressure inversion.** `+2` with 10 seconds against their 60. Objective eval
is nearly irrelevant. The right move is whichever is fastest to play, or which
burns the most of their clock.

Summary: in losing positions we take risk because downside is free. In winning
positions we sometimes take "risk" to reduce our own error probability. Both are
win-probability maximization. They look opposite on the board and are the same
underneath.

---

## 3. The delta metric

The organizing idea of the whole project:

```
delta = PracticalScore(best practical move)
      − PracticalScore(Stockfish's top move)
```

**How much expected human score does the honest answer gain over the engine answer?**

Delta is high when:

- We are losing and traps exist
- Both players are in time trouble (both error rates spiked)
- The position is sharp with one narrow save
- The opponent's natural-looking move loses

Delta is near zero when the position is simple enough that a modeled human finds
the right move anyway.

Every feature falls out of this number:

| Use | Mechanism |
|---|---|
| Study selection | Sort your games by delta → the moments worth reviewing |
| Live guidance | High delta = complicate; low delta = simplify |
| Product pitch | "Here's where the engine's advice and your actual best chance disagree" |
| Move ranking | The delta-maximizing move *is* the swindle |

If only one number ships, it is this one.

### Trap value

A per-move companion metric:

```
trap_value(move) = WP(after opponent's most likely reply)
                 − WP(after opponent's best reply)
```

How much does the position swing if they play the *natural* move instead of the
*correct* one? A move where the obvious reply loses is worth far more than eval
suggests. This is the number that makes a swindle a swindle.

---

## 4. Time model

Time is a first-class input, not a modifier. It enters in four distinct ways that
should stay separate in the design.

### 4.1 Opponent error rate scales with their clock — **v1**

Maia at 30 seconds is a meaningfully worse player than Maia at 5 minutes. Trap
value rises as their clock falls.

Implementation: this enters in **two** places, and they should not be conflated.

- **The reply distribution.** Shift the effective rating fed to Maia downward as
  their clock drops — a 1500 with 10 seconds plays closer to a 1100. On Maia-2/3
  this is a continuous `OppoElo` adjustment rather than a jump between independently
  trained nets (§5).
- **The win-probability curve.** Their clock is a direct input to `winprob.py`, not
  something laundered through a rating proxy.

The mapping is fit from Lichess data (§7), not guessed.

### 4.2 Our error rate scales with our clock — **v1**

The reason simplification has value when *we* are short on time. Complexity is a
cost we pay, not only one we impose.

This is no longer a bolt-on. It is `my_clock` and `my_rating` as arguments to the
fitted curve, plus `SelfElo` on Maia-3. The original framing — "`WinProb` should
not assume perfect play from us" — is satisfied structurally rather than by a
correction term, because the curve was fit on *actual human outcomes* from players
at that rating and clock. Their future errors are already priced in.

### 4.3 Move complexity costs the opponent time — **v2**

A forcing sequence they must calculate drains their clock. In bullet, "make them
think" can be worth more than a pawn.

**This is likely the genuine differentiator.** It stays v2 for scope reasons, but
it is *more tractable than it first appears* and should not be treated as research:

- Lichess carries `%clk` per move on billions of games. "How long does a 1300 spend
  on this position" is a supervised regression with abundant labels.
- Salant & Cherry, *Complexity and Satisficing* (Review of Economic Studies),
  analyzed ~227M choices from ~250k Lichess players on essentially this question.
- Anderson et al., *Assessing Human Error Against a Benchmark of Perfection*, models
  blunder probability from position difficulty, time remaining, and skill.

Deferred to v2 by scope, not by difficulty.

### 4.4 Flagging is a win condition — **v2**

At very low time this dominates everything else. A dead-lost position with 20
seconds against their 3 is not lost — it is winning on the clock. Requires 4.3 to
be meaningful, since it depends on predicting their time consumption.

---

## 5. Architecture

Python. `python-chess` is the standard board/UCI library and Maia ships as Leela
weights, so the ecosystem points here unambiguously.

### Components

```
┌─────────────────────────────────────────────────────┐
│                    swindlefish                      │
├─────────────────────────────────────────────────────┤
│  scoring.py    expectimax + win-prob objective      │
│  delta.py      the delta + trap-value metrics       │
│  winprob.py    fitted human WP(eval, rating, clock) │
│  timing.py     clock → WP-curve parameters          │
├──────────────────────┬──────────────────────────────┤
│  engines/stockfish   │  engines/maia                │
│  ground truth eval   │  human reply distribution    │
│  (centipawns)        │  at target rating            │
├──────────────────────┴──────────────────────────────┤
│  python-chess (board, UCI, PGN)                     │
└─────────────────────────────────────────────────────┘
```

### winprob.py — the human win-probability curve

**This is the most important component in the project, and the one most easily
gotten wrong.**

The obvious implementation is Stockfish's `UCI_ShowWDL`, which exposes win/draw/loss
probabilities directly and looks like it is already the right currency. **It is
not.** Stockfish's WDL model is fit from Fishtest data for *Stockfish playing
against Stockfish at 60+0.6s*. The Stockfish FAQ warns against this exact use case
in as many words:

> The probability of winning or drawing a game, of course, depends on the opponent
> and the time control. With bullet games, the draw rate will be lower, and against
> a weak opponent, even a negative evaluation could result in a win.

That caveat is the entire premise of this project.

The error is not cosmetic. At `-6.5` in self-play-Stockfish terms, WP ≈ 0. At
`-6.5` between two 1200s in blitz, the real win rate is meaningfully above zero.
**The human curve is far flatter and more spread out than the engine curve, and it
flattens further as rating drops and clocks shrink.** Using Stockfish's curve
systematically understates delta — it under-detects precisely the swindles this
project exists to find. Test 1 (§7) could then fail for reasons having nothing to
do with whether the idea is sound.

Lichess's published formula is human-calibrated and closer:

```
Win% = 50 + 50 × (2 / (1 + exp(-0.00368208 × centipawns)) − 1)
```

But it is a *single fixed curve* — rating-independent and clock-independent. §4.1
and §4.2 both require the curve to move with rating and clock. A fixed curve cannot
express that.

So: fit it ourselves.

```
WP(eval, my_rating, opp_rating, my_clock, opp_clock, ply)
```

The Lichess open database has ~6% of games annotated with `[%eval]` and carries
`%clk` clock times on every game since April 2017. That is
(eval, clock, rating, outcome) tuples in the billions — exactly the fit set needed.
A logistic on these features is a few hours of data work and is the single
highest-value thing in the project.

Two consequences worth noting:

- It collapses §4.1 and §4.2 from bolt-on "effective rating shift" hacks into
  *parameters of one fitted model*. `timing.py` shrinks from a fudge factor into a
  lookup into the curve.
- **The fitted curve is independently publishable.** "Here is the real
  win-probability curve at 1200 blitz, next to the engine's" is a result — and it
  exists before any expectimax runs. This materially de-risks the §10 scenario
  where Test 1 failing kills the project.

### Stockfish — ground truth

Provides the objective centipawn evaluation, consumed by `winprob.py` rather than
used directly as a score.

Used for: candidate move generation (top N, deliberately widened beyond the usual
3–4 to include moves eval dislikes), evaluating leaf positions, and computing the
blunder-fraction complexity proxy (§8).

Stockfish WDL is still worth logging as a comparison baseline — the gap between it
and the fitted human curve *is* a useful visualization — but it must not be the
scoring currency.

### Maia — the opponent model

The component that makes the project tractable. Maia is a family of neural nets
trained to predict *human* moves at given rating levels. It does not play well; it
plays **humanly** at a target rating. Maia at **1 node** gives a policy
distribution over moves — the probability a human of that rating plays each one.
That distribution is exactly the `P(reply | ...)` term in the scoring function.
Without Maia this would require building a human-move model from scratch.

Three generations exist and the choice matters:

| | What it is | Relevance here |
|---|---|---|
| **Maia-1** | Nine independent nets, 1100–1900, run via `lc0 go nodes 1`. GPL. | Works, but each rating band is trained *independently* — adjacent rating models can give sharply different predictions for the same position. |
| **Maia-2** | NeurIPS 2024. Single skill-aware model across the rating range. | Fixes the instability above: rating becomes a continuous, coherent axis rather than 100-point buckets. |
| **Maia-3** | CSSLab, Chessformer architecture. Native UCI engine. | `Elo`, `SelfElo`, `OppoElo`, `MultiPV`, plus a **WDL value head trained on human game outcomes**. Sizes 5M (CPU) / 23M / 79M. |

**Default to Maia-3, with Maia-1 as fallback.** Two reasons beyond raw accuracy:

- §4.1's plan is to shift the effective rating downward as the opponent's clock
  drops. On Maia-1 that shift slides along an *unstable, quantized* axis — the
  volatility between adjacent bands is a known criticism of the original models.
  Maia-2/3 make that shift continuous and meaningful.
- `SelfElo`/`OppoElo` conditioning is the natural home for §4.2 (our own error
  rate), which §8 flags as an open problem — "expensive, doubles engine calls,
  conceptually strange." A model that already conditions on *both* players' ratings
  addresses this far more cleanly than running a second Maia instance.

Maia-3's human-outcome WDL head is also a second, independent signal for
`winprob.py`. It does not replace the fitted curve — it is unlikely to be
clock-conditioned — but it should be benchmarked against the fitted logistic.

Note that Maia-3 speaking UCI with `MultiPV` natively means policy extraction is
largely a solved configuration problem rather than the open technical risk §11
originally treated it as.

### Control flow

```
position
   │
   ├─► Stockfish: top N candidate moves (N widened, ~8-12)
   │
   └─► for each candidate:
          │
          ├─► Maia(OppoElo, SelfElo, clocks): reply distribution
          │
          ├─► for each reply above probability threshold:
          │      ├─► Stockfish: centipawn eval
          │      └─► winprob.py: WP(eval, ratings, clocks, ply)
          │
          └─► score = Σ P(reply) × WP(reply)
   │
   └─► rank candidates by score
       delta = PracticalScore(best practical) − PracticalScore(engine move)
```

### Compute reality

Two engines plus a tree over reply distributions is heavy. Mitigations:

- Prune replies below a probability floor (~2%) — the tail contributes negligibly
- Cache positions aggressively; transpositions are common in shallow search
- Depth 2–3 of opponent modeling is the practical ceiling for a responsive tool
- v1 is offline post-game analysis, which relaxes latency requirements enormously

---

## 6. v1 scope

**A post-game analysis layer. Not a real-time engine.**

Rationale: it is the smallest thing that proves the scoring function works, and it
directly scratches the original itch. Real-time is the natural follow-on once the
core math is validated.

### What it does

1. Ingest a PGN (Chess.com / Lichess export)
2. Find positions where the game was decided or nearly decided
3. For each, compute delta and rank moves by practical score
4. Output, per interesting position:

```
Move 34. Position: -6.2 (lost)

  Game review said:  Kd7   →  "Best move"     (-6.2)
  swindlefish says:  Rh3+  →  "Blunder"       (-8.4)
                              practical: 31%   delta: +0.28

  Why: after Rh3+, Maia-1200 plays Kg2 (54% likely), which loses to Qf1#.
       Only Kf4 holds, and it looks unnatural.
```

That output format is the product. If it produces lines that make you go "oh,
I should have seen that," it works.

### Explicitly out of scope for v1

- Real-time play / UCI engine wrapper
- Opponent time-consumption modeling (§4.3)
- Flagging as a win condition (§4.4)
- Any UI beyond CLI text output
- Opponent-specific modeling (Maia models the *average* player at a rating)

---

## 7. Validation plan

**Before building any UI.** The core risk is that the scoring function does not
actually identify swindles, and no amount of interface hides that.

### Test 0 — calibration **(run this first)**

Maia's reply probabilities should be calibrated: when it says a human plays a move
40% of the time, that should happen ~40% of the time in held-out games. Likewise,
`winprob.py` should be calibrated against held-out Lichess outcomes: positions it
calls 30% should be won ~30% of the time at that rating and clock.

This was originally sequenced last. **That was wrong.** It gates everything
downstream — a miscalibrated `P(reply)` or a miscalibrated curve makes the weighted
sum meaningless, and every later test would then be debugging the wrong component.
It is also the cheapest of the tests. Run it first.

### Test 1 — retrospective swindle detection

Collect games from the Lichess database where a player was losing (worse than
`-3.0`) at 1000–1400 rating, in blitz/bullet.

Two groups, not one:

- **Escapes** — the player went on to win or draw.
- **Controls** — the player went on to lose.

At the position where the swing began (or the matched position in controls), check
how swindlefish ranks the move actually played.

**On the sampling bias:** games where a swindle *worked* are selected on the
opponent having erred. Measuring only those over-measures — you would be scoring
swindlefish on a sample constructed to make it look good. The control group is what
makes the test honest.

**Pass condition — pre-register before looking at results:**

- The played move appears in swindlefish's top 3 in escapes at a rate ≥15
  percentage points above Stockfish's top-3 rate on the same positions.
- Swindlefish's practical score *separates* escapes from controls — AUC ≥ 0.60 —
  while Stockfish's eval does not (AUC ≈ 0.5).

The separation criterion matters more than the top-3 criterion. If the two rankings
agree, the project has no reason to exist. Fixing the threshold in advance is what
keeps Test 1 falsifiable.

### Test 2 — delta correlates with real swings

Delta should predict where games actually turn. Compute delta across many
positions and check that high-delta positions are disproportionately where results
flip at club level.

### Test 3 — no damage in equal positions

In balanced positions (`-0.5` to `+0.5`), swindlefish's top move should closely
track Stockfish's. If it recommends speculative garbage from a level position, the
win-probability curve or its calibration is wrong.

**This is the most important negative test.** The theory predicts this behavior
automatically; if it does not appear, something in the objective is broken.

---

## 8. Open questions and risks

### Maia's bullet ceiling — **still the biggest open risk**

Maia does not model the clock at all. This is a documented limitation, not an
inference: the maia-chess issue tracker carries a long-standing "scaling to
time-control" thread, and the observed behavior is that Maia plays roughly the same
way regardless of time control. Bullet-specific blunder patterns — dropping pieces
at 3 seconds, premove exploits, mouse slips — are not captured.

The §4.1 rating-shift is an approximation on top of a model that has no clock axis,
and it may not hold at extreme low time. **This remains the weakest link.**

Partial mitigations, in order of cost:

- `winprob.py` *is* clock-conditioned (§5), so the win-probability half of the
  system handles time correctly even while the policy half does not. This confines
  the problem rather than solving it.
- Fit a low-time correction to the reply distribution from Lichess bullet `%clk`
  data — reweighting Maia's policy toward known time-pressure error modes.
- Validate the rating-shift approximation directly in Test 0: does Maia at shifted
  rating actually match observed low-clock human play? If it does not, say so
  publicly rather than papering over it.

Unresolved, and the honest answer may be that v1 restricts claims to blitz and
above.

### Modeling our own error rate — **largely resolved**

§2 requires `WinProb` to account for our future mistakes. The original worry was
that the natural implementation (Maia at our own rating) doubles engine calls and
is conceptually strange, since we are asking for advice precisely because we want
to play *better* than our rating.

Two developments retire most of this:

- **The fitted curve absorbs it structurally** (§4.2). `winprob.py` is fit on real
  outcomes from players at our rating and clock, so our own future error rate is
  already priced into the target variable. No correction term needed.
- **Maia-3's `SelfElo`** conditions on our rating natively, without a second engine
  instance.

For the residual need — a per-position complexity penalty — there is a cheap,
literature-backed proxy: **the fraction of legal moves that are blunders**, the
difficulty definition used in Anderson et al. It falls out of the widened multi-PV
sweep Stockfish is already running for candidate generation, so it costs
essentially nothing.

The "conceptually strange" objection stands and is worth keeping in view: a tool
advising us to play like our rating is not obviously what we want. The answer is
that we model our error rate to price *risk*, not to pick moves at that level.

### Average player vs. this player

Maia-1200 models the average 1200. It does not model the specific opponent, who
may be a tactically sharp positional weakling or the reverse.

*Out of scope for v1*, but this is a known technique rather than a research
frontier — see *Learning to Imitate with Less: Efficient Individual Behavior
Modeling in Chess* (2025) on personalization from limited games. Worth flagging as
a plausible paid-tier feature (§10) rather than a dead end.

### Where to draw the risk line

§2 argues no explicit threshold is needed. **This assumption should be tested
early** (Test 3). If the curve's calibration is off, a threshold like "only engage
practical scoring below `-2.0`" is the fallback — but it is a patch on a broken
objective, not a design goal.

### Ethical / fair-play note

A real-time version of this is engine assistance and is cheating in online play.
The post-game analysis framing (v1) is unambiguously fine — it is a study tool. A
live version should stay strictly a training aid against a local opponent, never
alongside a real game. Worth deciding deliberately rather than drifting into it.

---

## 9. Licensing

**Decision: GPL-3, committed from the start.**

Stockfish is GPL-3. Leela Chess Zero is GPL-3, and the original maia-chess repo
states GPL. GPL-3 is the safe default and there is no real benefit to fighting it —
revenue here comes from hosting, not from distributing binaries (see §10).

Commit `LICENSE` on day one rather than retrofitting. Relicensing later is painful
and gets worse with every outside contribution.

Two caveats on the reasoning, neither of which changes the decision:

- **Maia-2 and Maia-3 are separate repositories with their own licenses.** Do not
  assume GPL inheritance from Maia-1 — check the actual license before depending on
  either, particularly since §5 now defaults to Maia-3.
- **The copyleft argument is weaker than "linking" implies.** Driving Stockfish and
  lc0 as *subprocesses over UCI* is arm's-length communication, not linking, and the
  derivative-work claim there is contested at best.

Shipping GPL-3 anyway is still correct: it costs nothing given the hosted revenue
model, and it avoids an argument not worth having.

### The distribution vs. service distinction

Important and load-bearing for §10:

- **GPL copyleft triggers on distribution**, not on running software as a service.
- Stockfish is GPL, **not AGPL**. Running it server-side to power a web app does
  not obligate publishing the web app's source.

So a hosted service with Stockfish and lc0 on the backend is legally clear, and
the web layer could be closed-source if desired. The plan below open-sources the
engine anyway, for strategic reasons rather than legal ones.

---

## 10. Monetization

### Repo visibility

**Private until Test 1 passes. Public immediately after.**

The gate is validation, not polish. If the scoring function fails to beat
Stockfish at identifying swindles (§7, Test 1), the ability to pivot or abandon
quietly is worth more than early visibility. Once there is a real result, openness
becomes an asset rather than a liability.

### Why open source is the right call here

Not merely a license obligation — it is strategically correct:

- **The claim needs to be auditable.** "My engine says your blunder was actually
  correct" is counterintuitive and sounds like it could be nonsense. Credibility
  comes from a published scoring function plus validation numbers against real
  games. A black box making this claim will simply be disbelieved.
- **The code is not the moat.** Anyone technical could reimplement this from this
  document in a weekend. What is actually ownable: the validation dataset, the
  calibration tuning, and hosted convenience.
- **Precedent.** Maia itself achieved adoption by being published and
  reproducible.

### Structure: open-core, hosted

Engine and scoring function open source. The website is the paid product.

| Tier | Contents |
|---|---|
| **Free** | Paste a PGN, analyze one game, see delta and the top swindle per position. Genuinely useful and shareable on its own. |
| **Paid (~$5/mo)** | Connected Chess.com / Lichess account, auto-analysis of every game, "your highest-delta moments this month," tracking of practical play over time. |

The cost structure justifies the paywall honestly: two engines running expectimax
is real compute. Free-tier limits are explainable rather than artificial, which
matters for goodwill in this particular community.

### Market reality — deliberately unglamorous

Chess.com and Lichess both give analysis away, and Lichess is a nonprofit that
will never charge. **This project is not competing with them on analysis.** It
offers something they do not have at all — which is the right position, but it
means creating demand rather than capturing it.

Realistic outcomes, ordered by likelihood:

1. **Reputation asset.** A validated, novel chess tool with a clean writeup is a
   strong portfolio piece — considerably more so than another CRUD app. Highest
   expected value, and it does not depend on anyone paying.
2. **Small recurring revenue.** A few hundred users at $5/mo is meaningful side
   income. Realistic ceiling: roughly $500–5k/month. This is a side project, not
   a startup.
3. **Content flywheel.** "Swindles at every rating level, analyzed" is a fresh
   angle in a niche with a large existing audience.
4. **Acquisition or absorption.** Low probability, but Chess.com does acquire
   small tools, and a proven delta metric is the kind of feature they would want.

**The thing most likely to kill this is not competition — it is Test 1 failing.**
No monetization decision should be made before that result exists.

One hedge against that, from §5: the **fitted human win-probability curve is
publishable independent of Test 1**. "Here is the real win-probability curve at 1200
blitz, next to the engine's self-play curve" is a standalone result with an obvious
audience. If Test 1 fails, outcome 1 (reputation asset) survives on the strength of
that alone. Build the curve first partly for this reason.

### Sequencing

```
build v1  →  Test 1  →  writeup with real examples  →  public repo
          →  post to r/chess + Lichess forums  →  gauge demand
          →  only then: build the website
```

The validation writeup *is* the marketing. Nothing else is needed until it exists.

---

## 11. Immediate next steps

1. Create the repo **private**, with a GPL-3 `LICENSE` committed from the first
   commit (§9)
2. Set up `python-chess` + Stockfish + Maia; confirm both engines drive over UCI
3. **Fit the win-probability curve.** Download one month of Lichess standard rated
   games with `[%eval]` and `%clk`. Fit
   `WP(eval, my_rating, opp_rating, my_clock, opp_clock, ply)`. This replaces
   Stockfish WDL as the scoring currency (§5) and is a publishable artifact on its
   own, independent of everything downstream.
4. **Pick a Maia generation.** Benchmark Maia-1 / Maia-2 / Maia-3 on policy
   extraction and calibration. Prefer Maia-3 if its UCI `MultiPV` path works —
   native `Elo`/`SelfElo`/`OppoElo` conditioning removes the §4.1 rating-shift hack
   and most of the §8 self-modeling problem. Fall back to Maia-1 via
   `lc0 go nodes 1` if not.
5. **Run Test 0 (calibration)** on both the reply distribution and the fitted curve.
   Everything downstream is meaningless if this fails, and it is cheap.
6. Implement `score(move)` at depth 1 (opponent replies only, no recursion)
7. Pre-register Test 1's pass thresholds (§7), *then* run it — with the control
   group, not only the successful swindles
8. Only if Test 1 passes: widen to depth 2–3, add §4.3 timing, build output
   formatting
9. On a Test 1 pass: writeup → flip repo public → post to r/chess (§10 sequencing)

Steps 3 and 4 are the reordering that matters. The original plan treated Maia policy
extraction as "the single most important technical unknown"; with Maia-3 speaking
UCI natively that is now largely a configuration decision, and **the real unknown is
the win-probability curve.**

---

## 12. References

### Engines and models

- [Stockfish FAQ](https://official-stockfish.github.io/docs/stockfish-wiki/Stockfish-FAQ.html)
  — WDL model calibration conditions and the explicit warning against applying it
  to human games at other time controls (§5)
- [official-stockfish/WDL_model](https://github.com/official-stockfish/WDL_model)
  — how the WDL model is fit; useful as a template for fitting our own
- [CSSLab/maia-chess](https://github.com/CSSLab/maia-chess) — Maia-1, nine models
  1100–1900, GPL
- [Maia-1: Aligning Superhuman AI with Human Behavior (KDD 2020)](https://www.cs.toronto.edu/~ashton/pubs/maia-kdd2020.pdf)
- [Maia-2: A Unified Model for Human-AI Alignment in Chess (NeurIPS 2024)](https://arxiv.org/abs/2409.20553)
  — skill-aware attention; fixes cross-rating volatility
- [CSSLab/maia3](https://github.com/CSSLab/maia3) — Chessformer architecture, native
  UCI, `SelfElo`/`OppoElo`, human-outcome WDL head
- [maia-chess issue #64 — scaling to time-control](https://github.com/CSSLab/maia-chess/issues/64)
  — the documented clock-modeling gap (§8)
- [niklasf/python-chess](https://github.com/niklasf/python-chess)

### Data

- [Lichess open database](https://database.lichess.org/) — `%clk` since April 2017,
  `[%eval]` on ~6% of games; the fit set for `winprob.py`
- [Lichess win% formula](https://lichess.org/forum/lichess-feedback/which-centipawn-calculation-algorithm-is-lichess-currently-using)
  — human-calibrated but rating- and clock-independent; our starting point, not our
  destination

### Human error and complexity

- [Assessing Human Error Against a Benchmark of Perfection](https://arxiv.org/pdf/1606.04956)
  — Anderson et al.; blunder probability from difficulty, time, and skill. Source of
  the blunder-fraction complexity proxy (§8)
- [Complexity and Satisficing: Theory with Evidence from Chess](https://www.restud.com/wp-content/uploads/2025/05/manuscript.pdf)
  — Salant & Cherry; ~227M Lichess choices, relevant to §4.3
- [Learning to Imitate with Less: Efficient Individual Behavior Modeling in Chess](https://arxiv.org/pdf/2507.21488)
  — personalization from limited games (§8)
