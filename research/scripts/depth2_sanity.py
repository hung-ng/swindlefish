"""Plan 009 Phase 2 — does depth 2 beat depth 1 where the trap is known to be?

The second falsification point. ADR 013 found two-move traps with an engine search and
recorded the position and the trap move for each. This scores those same positions with
the practical scorer at depth 1 and depth 2, both at multipv 20, and asks how often the
trap move reaches the top three.

This sample is deliberately favourable: every position is known to contain exactly the
phenomenon depth 2 exists to see. If depth 2 does not beat depth 1 *here*, it will not
beat it on a random sample, and the gate is not worth paying for.

Usage:
    uv run python research/scripts/depth2_sanity.py --limit 30
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import chess

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import DEFAULT_DEPTH, StockfishEngine
from swindlefish.scoring import GameContext, rank_moves
from swindlefish.winprob.model import FittedWinProb

sys.path.insert(0, str(Path(__file__).parent))
from opponent_choice import (  # noqa: E402
    DEFAULT_OPPONENT,
    OPPONENT_CHOICES,
    build_opponent,
    engine_identities,
    routed_output,
)
from trap_positions import (  # noqa: E402
    MIN_APPARENT_CP,
    MIN_LEGAL_MOVES,
    load_positions,
)
from trap_probe import _natural_reply  # noqa: E402
from validate_scoring import load_temperature_params  # noqa: E402

TOP_N = 3
PROBE_MULTIPV = 20


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", default="data/trap_probe.json")
    parser.add_argument("--limit", type=int, default=30, help="positions to score")
    parser.add_argument("--depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--multipv", type=int, default=PROBE_MULTIPV)
    parser.add_argument("--out", default=None)
    parser.add_argument("--temperature", default="data/temperature_fit.json")
    parser.add_argument("--opponent", choices=OPPONENT_CHOICES, default=DEFAULT_OPPONENT)
    parser.add_argument(
        "--all-ranks",
        action="store_true",
        help="include traps already inside Stockfish's top five",
    )
    args = parser.parse_args()

    out = Path(args.out or routed_output("data/depth2_sanity.json", args.opponent))

    probe = Path(args.probe)
    if not probe.exists():
        raise SystemExit(f"{probe} not found — run scripts/trap_probe.py first")

    positions = load_positions(probe, args.limit, outside_top5=not args.all_ranks)
    if not positions:
        raise SystemExit("no positions survived the filter")

    print(
        f"{len(positions)} trap-bearing positions, top-{args.multipv} candidates, "
        f"depth {args.depth}",
        file=sys.stderr,
    )

    params = load_temperature_params(Path(args.temperature))
    winprob = FittedWinProb.load()
    ctx_template = dict(
        stm_rating=1500,
        opp_rating=1500,
        stm_clock=300.0,
        opp_clock=300.0,
        base_seconds=300.0,
        increment=0.0,
    )

    hits = {1: 0, 2: 0}
    ranks: dict[int, list[int]] = {1: [], 2: []}
    rows: list[dict] = []
    started = time.monotonic()

    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        opponent = build_opponent(args.opponent, engine, params)
        try:
            for index, record in enumerate(positions, start=1):
                board = chess.Board(record["fen"])
                trap = chess.Move.from_uci(record["move"])
                ctx = GameContext(**ctx_template)
                row = {
                    "fen": record["fen"],
                    "move": record["move"],
                    "probe_rank": record["rank"],
                    "legal_moves": record["legal_moves"],
                }
                for search_depth in (1, 2):
                    ranked = rank_moves(
                        board,
                        ctx,
                        engine=engine,
                        opponent=opponent,
                        winprob=winprob,
                        multipv=args.multipv,
                        depth=args.depth,
                        search_depth=search_depth,
                    )
                    order = [item.move for item in ranked]
                    position = order.index(trap) + 1 if trap in order else None
                    row[f"depth{search_depth}_rank"] = position
                    if position is not None:
                        ranks[search_depth].append(position)
                        if position <= TOP_N:
                            hits[search_depth] += 1

                    # Per-position economics, at depth 2 only — the depth the trap
                    # needs to be visible at. A ranked trap is only *correct* when
                    # bait probability x payoff beats the safest line, and at the
                    # measured ~2.3% human take-rate the payoff must be worth ~40x
                    # the safe line's margin. Recording it bounds the achievable
                    # top-3 rate independently of ranking quality: if few positions
                    # clear the bar at all, no amount of ranking skill can help.
                    if search_depth == 2:
                        scores = {item.move: item.practical_score for item in ranked}
                        trap_score = scores.get(trap)
                        best_score = ranked[0].practical_score if ranked else None
                        after = board.copy(stack=False)
                        after.push(trap)
                        bait_probability = None
                        if not after.is_game_over():
                            natural = _natural_reply(after, engine, args.depth)
                            if natural is not None:
                                distribution = opponent.replies(
                                    after,
                                    ctx.opp_rating,
                                    ctx.opp_clock,
                                    top_k=args.multipv,
                                )
                                total = sum(distribution.values())
                                if total > 0:
                                    bait_probability = distribution.get(natural, 0.0) / total
                        # The comparison is against the best *alternative*, excluding
                        # the trap itself. Comparing against `ranked[0]` — which is the
                        # trap whenever the trap wins — makes the margin <= 0 by
                        # construction, so "how often does the trap clear the bar"
                        # could only ever answer zero. That defect produced a
                        # meaningless "0/188" in the first Plan 011 Phase 2 run; the
                        # numbers it fed were descriptive only and no pre-registered
                        # criterion read them.
                        alternatives = [
                            item.practical_score for item in ranked if item.move != trap
                        ]
                        best_alternative = max(alternatives) if alternatives else None
                        row["bait_probability"] = bait_probability
                        row["trap_score"] = trap_score
                        row["best_score"] = best_score
                        row["best_alternative_score"] = best_alternative
                        # Positive when the trap outscores every alternative under this
                        # model — the arithmetic having worked out.
                        row["score_margin"] = (
                            trap_score - best_alternative
                            if trap_score is not None and best_alternative is not None
                            else None
                        )

                rows.append(row)
                print(
                    f"  {index}/{len(positions)} {record['move']:6} "
                    f"probe={record['rank']:2}  d1={row['depth1_rank']}  "
                    f"d2={row['depth2_rank']}",
                    file=sys.stderr,
                )
            # Read before `close()`: the lc0 pool reports its build while it is open.
            engines = engine_identities(engine, opponent)
        finally:
            opponent.close()

    total = len(positions)
    rate1, rate2 = hits[1] / total, hits[2] / total
    mean1 = sum(ranks[1]) / len(ranks[1]) if ranks[1] else 0.0
    mean2 = sum(ranks[2]) / len(ranks[2]) if ranks[2] else 0.0
    improved = sum(
        1
        for row in rows
        if row["depth1_rank"] and row["depth2_rank"] and row["depth2_rank"] < row["depth1_rank"]
    )
    worsened = sum(
        1
        for row in rows
        if row["depth1_rank"] and row["depth2_rank"] and row["depth2_rank"] > row["depth1_rank"]
    )

    # The economics bound: how many positions the trap wins on this model's own terms.
    baits = [r["bait_probability"] for r in rows if r.get("bait_probability") is not None]
    favourable = sum(1 for r in rows if r.get("score_margin") is not None and r["score_margin"] > 0)
    scored = sum(1 for r in rows if r.get("score_margin") is not None)

    print("\nDEPTH-2 SANITY CHECK (trap-bearing positions)")
    print(f"  positions:                 {total}")
    print(f"  trap move in top {TOP_N}, depth 1: {hits[1]}/{total} ({rate1:.1%})")
    print(f"  trap move in top {TOP_N}, depth 2: {hits[2]}/{total} ({rate2:.1%})")
    print(f"  margin:                    {(rate2 - rate1) * 100:+.1f}pp")
    print(f"  mean rank of the trap:     depth 1 {mean1:.1f} -> depth 2 {mean2:.1f}")
    print(f"  trap ranked higher at depth 2: {improved}, lower: {worsened}")

    print("\n  ECONOMICS (depth 2) — bounds the achievable top-3 rate")
    if baits:
        print(f"    bait probability, median:  {statistics.median(baits):.4f}")
        print(f"    bait probability, mean:    {statistics.fmean(baits):.4f}")
    if scored:
        print(
            f"    trap outscores every alternative: {favourable}/{scored} "
            f"({favourable / scored:.1%})"
        )
        print(
            "    (a trap ranking outside this set cannot be the correct "
            "recommendation under this model, however well ranking works)"
        )

    summary = {
        "opponent": args.opponent,
        "positions": total,
        "engines": engines,
        "depth": args.depth,
        "multipv": args.multipv,
        "top_n": TOP_N,
        "filter": {
            "min_legal_moves": MIN_LEGAL_MOVES,
            "min_apparent_cp": MIN_APPARENT_CP,
            "outside_top5_only": not args.all_ranks,
        },
        "top3_hits": {"depth1": hits[1], "depth2": hits[2]},
        "top3_rate": {"depth1": rate1, "depth2": rate2},
        "margin_pp": (rate2 - rate1) * 100,
        "mean_rank": {"depth1": mean1, "depth2": mean2},
        "improved": improved,
        "worsened": worsened,
        "economics": {
            "median_bait_probability": statistics.median(baits) if baits else None,
            "mean_bait_probability": statistics.fmean(baits) if baits else None,
            "trap_outscores_alternatives": favourable,
            "scored_positions": scored,
        },
        "rows": rows,
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
        "elapsed_seconds": time.monotonic() - started,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
