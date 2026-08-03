"""Why can't the scorer rank traps it can see? — the one untested link.

Plan 009 Phase 2 measured that depth-2 scoring finds ADR 013's traps in its candidate
list, evaluates their payoff lines, and still ranks them around 11th of 20. Two very
different failures produce that:

- **The opponent model starves the payoff.** If the reply that walks into the trap gets
  near-zero probability, the payoff is multiplied by ~0 and never reaches the expected
  score. The scoring function would be fine and the *input* would be at fault — a
  fixable defect, and ADR 006 Test 0 already measured the model as ~17pp overconfident
  at the top of its range.
- **The win-probability curve swallows the payoff.** If the trap-springing reply gets
  real weight and the move *still* does not rank, the objective itself is not valuing
  swindles, which is a far worse place to be.

This distinguishes them without new engine machinery: play the trap, ask the opponent
model for its distribution, and read off the weight on the reply the probe said walks
in. `trap_probe.py` modelled that reply as the highest-value capture available, so the
same rule is used here rather than re-deriving it.

Usage:
    uv run python scripts/trap_weight_diagnostic.py
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

import chess

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import DEFAULT_DEPTH, StockfishEngine

sys.path.insert(0, str(Path(__file__).parent))
from opponent_choice import (  # noqa: E402
    DEFAULT_OPPONENT,
    OPPONENT_CHOICES,
    UNTRUNCATED_TOP_K,
    build_opponent,
    routed_output,
)
from trap_positions import load_positions  # noqa: E402
from trap_probe import _natural_reply  # noqa: E402
from validate_scoring import load_temperature_params  # noqa: E402

# Below this, the payoff line is multiplied by so little that it cannot move an
# expected score regardless of how good the trap is. Retained as ADR 014's descriptive
# starvation flag — it is *not* Plan 010's PASS bar; see CALIBRATION_BAND below.
STARVED_THRESHOLD = 0.05

# Plan 010's pre-registered Phase 1 criterion, read on the untruncated policy.
#
# A separate *support* criterion — trap reply present in >=50% of positions — was
# specified alongside this one and retired during Phase 0, before Maia was measured.
# It did not discriminate: `StockfishNoise` scored 100% support untruncated, because
# its support is `engine.candidates(multipv=top_k)` and a `top_k` of 256 simply
# returns every legal reply. The bait is *present* at a weight of 0.00001. So the
# criterion measured "did we ask for enough moves", not "can this model represent the
# bait", and would have passed all three models. Presence is not the binding property;
# mass is, and the calibration band below already tests it — `StockfishNoise` fails it
# below, which is the correct verdict. The truncated view is retained as a diagnostic
# and still reproduces ADR 014's 24.2% exactly.
#
# Calibration is checked against ground truth rather than against zero. Humans took
# severe bait (>=500cp loss) 48/2,080 = 2.3% [1.7%, 3.1%] over 18,000 scanned moves
# (`data/human_bait_rate.json`), and ADR 013's traps swing a median ~720cp, so 2.3% is
# the anchor. The band is deliberately an order of magnitude either side: below it the
# payoff is starved in practice, above it the model over-recommends traps and the
# flag belongs here, before Phase 2, not after.
#
# The former single bar — median weight >= 0.05 — is retired. It was ADR 014's
# starvation tripwire against weights of ~1e-8, where any nonzero-vs-zero cut would do;
# promoted to a PASS criterion it silently demanded a model ~2x overconfident about
# bait, so a perfectly calibrated model would have failed it.
CALIBRATION_BAND = (0.01, 0.10)

# Plan 012. The measured human severe-bait take rate (`data/human_bait_rate.json`:
# 48/2,080 = 2.3% on captures losing >=500cp), used as the bar for "the human model
# expects this bait to work".
HUMAN_BAIT_RATE = 0.023

# A bait the engine ranks this highly is not really bait — ADR 016's baseline
# stratifier, which beat the Maia one and thereby confounded Plan 011.
DIVERGENCE_ENGINE_RANK = 3


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    # Two selection routes. `--sanity` reads positions from a `depth2_sanity` output,
    # which is how ADR 014 and ADR 015 were measured and is kept so those runs remain
    # reproducible. `--probe` selects straight from the trap probe using the shared
    # filter, which makes this instrument independent of the scorer — Plan 011 needs
    # bait weights over the full 188-FEN pool before any scoring run exists.
    parser.add_argument("--sanity", default="data/depth2_sanity_120.json")
    parser.add_argument("--probe", default=None, help="select from data/trap_probe.json instead")
    parser.add_argument("--limit", type=int, default=188, help="positions, with --probe")
    parser.add_argument(
        "--all-ranks",
        action="store_true",
        help="with --probe: include traps already inside Stockfish's top five",
    )
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--temperature", default="data/temperature_fit.json")
    parser.add_argument("--opponent", choices=OPPONENT_CHOICES, default=DEFAULT_OPPONENT)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    out = Path(args.out or routed_output("data/trap_weight_diagnostic.json", args.opponent))

    if args.probe:
        source = Path(args.probe)
        if not source.exists():
            raise SystemExit(f"{source} not found — run scripts/trap_probe.py first")
        # Normalised to the sanity file's shape. `depth2_rank` is absent by
        # construction here: this route runs *before* any scoring, which is the point
        # of it. Consumers must treat the key as optional.
        rows = [
            {"fen": r["fen"], "move": r["move"], "probe_rank": r["rank"], "depth2_rank": None}
            for r in load_positions(
                source, args.limit, outside_top5=not args.all_ranks
            )
        ]
    else:
        source = Path(args.sanity)
        if not source.exists():
            raise SystemExit(f"{source} not found — run scripts/depth2_sanity.py first")
        rows = json.loads(source.read_text())["rows"]
    if not rows:
        raise SystemExit("no positions selected")

    params = load_temperature_params(Path(args.temperature))
    print(
        f"{len(rows)} trap positions, opponent {args.opponent}, "
        f"truncated top_k {args.top_k}",
        file=sys.stderr,
    )

    records: list[dict] = []
    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        opponent = build_opponent(args.opponent, engine, params)
        try:
            for index, row in enumerate(rows, start=1):
                board = chess.Board(row["fen"])
                trap = chess.Move.from_uci(row["move"])
                if trap not in board.legal_moves:
                    continue
                after = board.copy(stack=False)
                after.push(trap)
                if after.is_game_over():
                    continue

                # The reply the probe said walks into the trap.
                natural = _natural_reply(after, engine, args.depth)
                if natural is None:
                    continue

                # Both views of the same policy. The untruncated one carries Phase 1's
                # criteria; the truncated one exists to show whether the 20-reply width
                # would itself reintroduce the starvation this plan is escaping. For
                # `StockfishNoise` the two coincide, which is the Phase 0 regression
                # check: its untruncated numbers must equal the ADR 014 baseline.
                measured = {}
                for label, top_k in (
                    ("untruncated", UNTRUNCATED_TOP_K),
                    ("truncated", args.top_k),
                ):
                    distribution = opponent.replies(after, 1500, 300.0, top_k=top_k)
                    total = sum(distribution.values())
                    weight = (
                        distribution.get(natural, 0.0) / total if total > 0 else 0.0
                    )
                    ranked = sorted(distribution.items(), key=lambda item: -item[1])
                    place = next(
                        (
                            i
                            for i, (move, _) in enumerate(ranked, start=1)
                            if move == natural
                        ),
                        None,
                    )
                    measured[label] = {
                        "weight": weight,
                        "reply_rank": place,
                        "in_support": place is not None,
                        "support_size": len(distribution),
                    }

                # Plan 012's divergence flag. A swindle needs a reply that is tempting
                # to a human *and* bad by the engine's reckoning; where the engine also
                # ranks the reply highly the position is not a trap but a line both
                # players see. ADR 016 found those two conditions coincide in 81% of
                # high-mass positions, which is what confounded Plan 011.
                engine_rank = measured["truncated"]["reply_rank"]
                divergent = measured["untruncated"]["weight"] >= HUMAN_BAIT_RATE and (
                    engine_rank is None or engine_rank > DIVERGENCE_ENGINE_RANK
                )

                records.append(
                    {
                        "fen": row["fen"],
                        "move": row["move"],
                        "natural_reply": natural.uci(),
                        "divergent": divergent,
                        # Flat keys keep the untruncated view — the one Phase 1 reads —
                        # compatible with ADR 014's records and any existing consumer.
                        "weight": measured["untruncated"]["weight"],
                        "reply_rank": measured["untruncated"]["reply_rank"],
                        "in_support": measured["untruncated"]["in_support"],
                        "support_size": measured["untruncated"]["support_size"],
                        "truncated": measured["truncated"],
                        "depth2_rank": row["depth2_rank"],
                    }
                )
                if index % 20 == 0:
                    print(f"  {index}/{len(rows)}", file=sys.stderr)
        finally:
            opponent.close()

    if not records:
        raise SystemExit("no positions survived — nothing to report")

    def summarise(view: str) -> dict:
        """Phase 1's two criteria over one view of the policy."""
        if view == "untruncated":
            weights = [r["weight"] for r in records]
            present = [r["in_support"] for r in records]
            sizes = [r["support_size"] for r in records]
        else:
            weights = [r["truncated"]["weight"] for r in records]
            present = [r["truncated"]["in_support"] for r in records]
            sizes = [r["truncated"]["support_size"] for r in records]
        total = len(records)
        support_rate = sum(present) / total
        median_weight = statistics.median(weights)
        low, high = CALIBRATION_BAND
        return {
            "positions": total,
            "mean_weight": statistics.fmean(weights),
            "median_weight": median_weight,
            "min_weight": min(weights),
            "max_weight": max(weights),
            "mean_support_size": statistics.fmean(sizes),
            "in_support": sum(present),
            "support_rate": support_rate,
            "outside_support": total - sum(present),
            "starved": sum(1 for w in weights if w < STARVED_THRESHOLD),
            "calibration_pass": low <= median_weight <= high,
            "calibration_position": (
                "below" if median_weight < low
                else "above" if median_weight > high
                else "in band"
            ),
        }

    views = {view: summarise(view) for view in ("untruncated", "truncated")}
    primary = views["untruncated"]

    def report(label: str, view: dict) -> None:
        print(f"\n  [{label}]  mean support size {view['mean_support_size']:.1f}")
        print(f"    mean weight on the trap reply: {view['mean_weight']:.4f}")
        print(f"    median:                        {view['median_weight']:.4f}")
        print(f"    min / max:                     "
              f"{view['min_weight']:.4f} / {view['max_weight']:.4f}")
        print(f"    reply in support:              {view['in_support']}/"
              f"{view['positions']} ({view['support_rate']:.1%})  [descriptive]")
        print(f"    starved (<{STARVED_THRESHOLD}):                 "
              f"{view['starved']}/{view['positions']} "
              f"({view['starved'] / view['positions']:.1%})")
        print(f"    CALIBRATION ({CALIBRATION_BAND[0]}–{CALIBRATION_BAND[1]}):        "
              f"{'PASS' if view['calibration_pass'] else 'FAIL'} "
              f"({view['calibration_position']})")

    divergent = sum(1 for r in records if r["divergent"])
    high_mass = sum(1 for r in records if r["weight"] >= HUMAN_BAIT_RATE)

    print(f"\nTRAP-REPLY WEIGHT DIAGNOSTIC — opponent {args.opponent}")
    print(f"  positions: {len(records)}")
    print(f"\n  DIVERGENCE (Plan 012) — bait mass >= {HUMAN_BAIT_RATE} "
          f"AND engine rank > {DIVERGENCE_ENGINE_RANK}")
    print(f"    high-mass:  {high_mass}/{len(records)} ({high_mass / len(records):.1%})")
    print(f"    divergent:  {divergent}/{len(records)} "
          f"({divergent / len(records):.1%})   <- the population Plan 012 needs")
    if high_mass:
        print(f"    convergent: {high_mass - divergent}/{high_mass} of high-mass "
              f"({(high_mass - divergent) / high_mass:.1%}) — engine likes the bait too")
    report("untruncated — Phase 1 criteria", primary)
    report(f"truncated to top {args.top_k} — diagnostic", views["truncated"])

    # Truncation is an instrument parameter, not a finding. At a ~2.3% human take-rate
    # the bait can legitimately rank outside a top-20 policy, so narrowing for
    # "fairness" can reimpose exactly the starvation ADR 014 diagnosed. Only actionable
    # for a model that passes calibration untruncated: where the untruncated policy
    # already fails on mass, width is not what is wrong with it.
    truncation_harms = (
        primary["calibration_pass"] and not views["truncated"]["calibration_pass"]
    )

    if primary["calibration_pass"]:
        verdict = (
            f"CALIBRATION PASSES — median weight {primary['median_weight']:.4f} on the "
            f"trap-springing reply, inside the {CALIBRATION_BAND[0]}–"
            f"{CALIBRATION_BAND[1]} band around the measured 2.3% human severe-bait "
            "rate. The model can represent the bait with real mass; Phase 2 is a fair "
            "test."
        )
    else:
        verdict = (
            f"CALIBRATION FAILS (median {primary['median_weight']:.4f}, "
            f"{primary['calibration_position']} the {CALIBRATION_BAND[0]}–"
            f"{CALIBRATION_BAND[1]} band around the 2.3% human severe-bait rate). "
        )
        if primary["calibration_position"] == "below":
            verdict += (
                f"The payoff line is starved under {args.opponent} regardless of the "
                "reply being nominally in support. Humans take severe bait 2.3% of the "
                "time (CI excluding zero), so this is a statement about the model, not "
                "about humans, and it does not close the move-level objective."
            )
        else:
            verdict += (
                "The model over-credits the bait and would over-recommend traps; any "
                "Phase 2 ranking lift bought at this weight is an artifact."
            )
    if truncation_harms:
        verdict += (
            f" WARNING: truncating to top {args.top_k} drops the median weight to "
            f"{views['truncated']['median_weight']:.4f} and fails calibration. The "
            "reply width is an instrument parameter — widen it before Phase 2; do not "
            "run Phase 2 at a width shown to starve."
        )
    print(f"\nVERDICT: {verdict}")

    out.write_text(
        json.dumps(
            {
                "opponent": args.opponent,
                "positions": len(records),
                "top_k": args.top_k,
                "untruncated_top_k": UNTRUNCATED_TOP_K,
                "starved_threshold": STARVED_THRESHOLD,
                "calibration_band": list(CALIBRATION_BAND),
                "human_severe_bait_rate": HUMAN_BAIT_RATE,
                "divergence_engine_rank": DIVERGENCE_ENGINE_RANK,
                "high_mass": high_mass,
                "divergent": divergent,
                # Flat keys mirror the untruncated view for comparability with ADR 014.
                "mean_weight": primary["mean_weight"],
                "median_weight": primary["median_weight"],
                "starved": primary["starved"],
                "outside_support": primary["outside_support"],
                "calibration_pass": primary["calibration_pass"],
                "truncation_harms_calibration": truncation_harms,
                "views": views,
                "verdict": verdict,
                "rows": records,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
