# 002 — Maia's rating-shift proxy for time pressure

**Date:** 2026-08-01
**Status:** accepted

## Context

Maia models "what a human of rating R plays". It has **no clock axis**.
`design.md` §4.1 proposed proxying time pressure by shifting the effective rating
fed to Maia downward — a 1500 player with five seconds left is modelled as a calmer
1300. Whether that works decides whether "works with any games" is achievable, so
Plan 001 Phase 4 set out to measure it before `scoring.py` is built on the assumption.

**Method.** 12,000 positions from 1,318 games, 2,000 per clock bucket, players
restricted to 1300–1700 so a ±200 shift stays inside Maia's 1100–1900 range and the
measurement is not censored at the edges. Every position scored under all nine
networks; the best-fitting network per bucket gives Δ = best-fit − actual rating.

## Decision

**Adopt the proxy for slow play only, and treat it as unavailable below ~2 minutes.**
Ship general, document the bullet caveat honestly — the plan's middle outcome.

## The measurement

| Clock | n | actual | best-fit | Δ | paired *t* | real? |
|---|---|---|---|---|---|---|
| `<10s` | 2,000 | 1516 | 1416 | −100 | +1.06 | **no** |
| `10-30s` | 2,000 | 1521 | 1495 | −25 | +0.00 | **no** |
| `30s-1m` | 2,000 | 1525 | 1525 | −1 | +0.00 | **no** |
| `1-2m` | 2,000 | 1521 | 1540 | +19 | +0.00 | **no** |
| `2-5m` | 2,000 | 1517 | 1673 | +156 | +2.28 | yes |
| `>5m` | 2,000 | 1500 | 1606 | +106 | +3.49 | yes |

Read naively, Δ slides smoothly from +106 to −100 — a 206-point spread that looks
exactly like the proxy working. **That reading is wrong**, and it is the trap this
ADR exists to record.

An argmax over nine networks always names a winner. The question is whether the
winner is *better* than the network matching the player's own rating. Paired
t-tests (pairing removes position difficulty, which is shared across networks and
otherwise swamps the comparison) say it is not, at any clock under two minutes.

Direct paired comparison against maia-1500 makes the asymmetry concrete:

```
>5m   (calm)        maia-1600  t=+3.11   maia-1400  t=-3.13   maia-1100  t=-7.13
<10s  (scrambling)  maia-1400  t=+1.06   maia-1600  t=-2.02   maia-1900  t=-6.80
```

When calm, Maia's rating axis discriminates: 1600 is genuinely better than 1500,
and moving away in either direction is genuinely worse. When scrambling, nothing
beats 1500 — only the far extreme (1900) is clearly worse. Fit quality also
degrades overall: mean log-likelihood falls from −1.52 at `>5m` to −1.68 at `<10s`.

The flatness is the finding. Across the entire 800-point rating range, mean
log-likelihood varies by only 0.07–0.13 nats and top-1 accuracy by 2–4pp — at
`<10s`, top-1 spans 46.4%–48.4% across all nine networks, which is noise.

## Alternatives considered

- **Accept Δ at face value and ship §4.1 as designed.** Rejected: the significance
  testing shows Δ below 2 minutes is an argmax over indistinguishable options.
  Building `scoring.py` on it would encode noise as a modelling assumption, which is
  precisely the failure Phase 4 was scheduled to prevent.
- **Clamp Δ and use it everywhere anyway.** Rejected for the same reason. A clamp
  would hide the collapse rather than represent it.
- **Build a clock-conditioned reply model now.** This is the honest fix, and the
  plan's third outcome. Not adopted here because it is a much larger project
  (retraining or fine-tuning a policy network with a clock input) and the measured
  result does not force it yet: the proxy is sound where most games are played.

## Consequences

**Makes easy:** slow and rapid play, where the rating axis demonstrably works.
`reply_distribution()` can shift ratings for `>2m` positions with evidence behind it.

**Makes hard:** bullet, and blitz time scrambles — exactly the regime Phase 2 showed
matters most, where 23% of saves come from opponents flagging. The project's
strongest effect sits in the regime where its opponent model is weakest.

**Watch for:**

- Do not read `delta_loglik` from `data/maia_delta.json` without checking
  `peak_significant` alongside it. The script now reports both and its `interpret()`
  refuses to call the proxy working when the peak is not distinguishable, but the
  raw Δ column remains seductive.
- Δ is measured for **1300–1700 players only**. Whether it holds at 800 or 2200 is
  unmeasured; Maia's range makes it hard to measure at the extremes.
- The `<10s` bucket has a mean clock of 6.7s, so it covers the scramble but not
  true bullet increments. A dedicated bullet measurement would need its own dataset.
- `MaiaEngine` sets `PolicyTemperature 1.0`. lc0's default (1.359) is tuned for
  search and would flatten the policy being read as a prediction. Any future change
  to that setting invalidates these numbers.
