"""Plan 005 follow-on — does flattening the opponent model buy ranking headroom?

ADR 008 measured why the top-three margin collapsed: at the fitted parameters the
reply distribution is sharp (mean top-reply probability 0.673, entropy 0.834 nats
against 2.996 for uniform over 20), and a near-deterministic opponent makes expected
score approach a monotone function of the move's own evaluation. The practical
ranking then converges on the engine ranking.

The fitted `T` maximises the likelihood of human replies. It was never chosen to
maximise ranking quality, and ADR 006 showed those are different objectives — the
flatter hand-set values gave +4.8pp uplift while predicting replies *worse*.

This sweeps a multiplier on the fitted `base_cp` and reports, on the same grid, the
**cost** (held-out log-likelihood of the played reply, in nats/move) against the
**benefit** (top-three margin over Stockfish, and centred AUC). The read is
pre-registered in docs/plans/005-auc-paradox-decomposition.md: a point must reach the
unchanged +15pp §7 margin while giving up under 0.10 nats/move.

Usage:
    uv run python scripts/temperature_sweep.py --regime secondary
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import chess
import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import DEFAULT_MULTIPV, StockfishEngine
from swindlefish.opponent import DEFAULT_TOP_K, StockfishNoise
from swindlefish.scoring import GameContext, rank_moves
from swindlefish.winprob.model import FittedWinProb

sys.path.insert(0, str(Path(__file__).parent))
from fit_temperature import collect, log_likelihood, split_by_game  # noqa: E402
from validate_scoring import (  # noqa: E402
    DEFAULT_FIT_PATH,
    auc,
    limit_per_group,
    load_temperature_params,
    select,
)

# Multipliers on the fitted `base_cp`. 1.0 is the likelihood optimum; everything
# above it trades predictive accuracy for a flatter reply distribution.
MULTIPLIERS = (1.0, 1.5, 2.0, 3.0, 4.5, 7.0, 10.0, 20.0, 50.0)

# Pre-registered read (Plan 005 follow-on), fixed before measurement.
MARGIN_REQUIRED = 0.15
MAX_NATS_COST = 0.10


def rank_at(
    frame: pl.DataFrame,
    params: dict[str, float],
    *,
    engine: StockfishEngine,
    winprob: FittedWinProb,
    multipv: int,
    top_k: int,
    depth: int,
) -> dict[str, float]:
    """Top-three margin and centred AUC at one parameter set."""
    sf_hits: list[int] = []
    practical_hits: list[int] = []
    spreads: dict[str, list[float]] = {"escape": [], "control": []}

    for row in frame.iter_rows(named=True):
        board = chess.Board(row["fen"])
        played = chess.Move.from_uci(row["played_uci"])
        ctx = GameContext(
            stm_rating=row["stm_rating"],
            opp_rating=row["opp_rating"],
            stm_clock=row["stm_clock"],
            opp_clock=row["opp_clock"],
            base_seconds=row["base_seconds"],
            increment=row["increment"],
            ply=row.get("ply", 0),
        )
        opponent = StockfishNoise(
            engine=engine,
            base_seconds=row["base_seconds"],
            increment=row["increment"],
            depth=depth,
            **params,
        )
        candidates = engine.candidates(board, multipv=multipv, depth=depth)
        ranked = rank_moves(
            board,
            ctx,
            engine=engine,
            opponent=opponent,
            winprob=winprob,
            multipv=multipv,
            top_k=top_k,
            depth=depth,
        )
        if not candidates or not ranked:
            continue

        if row["group"] == "escape":
            sf_hits.append(int(played in [move for move, _ in candidates][:3]))
            practical_hits.append(int(played in [item.move for item in ranked[:3]]))
        if len(ranked) >= 2:
            scores = [item.practical_score for item in ranked]
            spreads[row["group"]].append(statistics.pstdev(scores))

    n = len(practical_hits)
    sf_rate = sum(sf_hits) / n if n else 0.0
    practical_rate = sum(practical_hits) / n if n else 0.0
    return {
        "n_escapes": n,
        "stockfish_top3": sf_rate,
        "swindlefish_top3": practical_rate,
        "margin": practical_rate - sf_rate,
        "centred_auc": auc(spreads["escape"], spreads["control"]),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/swindles.parquet")
    parser.add_argument("--regime", choices=("primary", "secondary"), default="secondary")
    parser.add_argument("--moves", default="data/moves.parquet")
    parser.add_argument("--fit", default=DEFAULT_FIT_PATH)
    parser.add_argument("--multipv", type=int, default=DEFAULT_MULTIPV)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--depth", type=int, default=12)
    parser.add_argument("--limit", type=int, default=None, help="rows per group")
    parser.add_argument("--ll-limit", type=int, default=4000, help="positions for cost")
    parser.add_argument("--out", default="data/temperature_sweep.json")
    args = parser.parse_args()

    data_path = Path(args.data)
    if not data_path.exists():
        raise SystemExit(f"{data_path} not found — run scripts/sample_swindles.py first")

    fitted = load_temperature_params(Path(args.fit))
    print(f"fitted parameters: {fitted}", file=sys.stderr)

    frame = limit_per_group(select(pl.read_parquet(data_path), args.regime), args.limit)
    if frame.height == 0:
        raise SystemExit(f"no positions match the {args.regime} regime")
    print(f"{args.regime}: {frame.height} gate positions", file=sys.stderr)

    moves = pl.read_parquet(args.moves).filter(pl.col("base_seconds") > 0)
    if args.ll_limit:
        moves = moves.head(args.ll_limit)

    winprob = FittedWinProb.load()
    started = time.monotonic()

    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        # The engine stage does not depend on the parameters, so losses for the
        # likelihood arm are extracted once and scored across the whole sweep.
        print(f"collecting reply losses on {moves.height} moves", file=sys.stderr)
        ll_rows = collect(moves, engine, args.depth, args.top_k)
        _, held_out = split_by_game(ll_rows, holdout=0.3)
        print(f"  held-out: {len(held_out)} positions\n", file=sys.stderr)

        results = []
        for multiplier in MULTIPLIERS:
            params = dict(fitted)
            params["base_cp"] = fitted["base_cp"] * multiplier
            cost = log_likelihood(
                held_out,
                params["base_cp"],
                params["rating_slope"],
                params["scramble_gain"],
            )
            ranking = rank_at(
                frame,
                params,
                engine=engine,
                winprob=winprob,
                multipv=args.multipv,
                top_k=args.top_k,
                depth=args.depth,
            )
            results.append(
                {
                    "multiplier": multiplier,
                    "base_cp": params["base_cp"],
                    "held_out_ll": cost,
                    **ranking,
                }
            )
            elapsed = (time.monotonic() - started) / 60
            print(
                f"  x{multiplier:<5} base_cp {params['base_cp']:>7.1f}  "
                f"LL {cost:>8.4f}  margin {ranking['margin']:+7.1%}  "
                f"[{elapsed:.0f} min]",
                file=sys.stderr,
            )

    baseline_ll = results[0]["held_out_ll"]
    print(f"\nTEMPERATURE SWEEP ({args.regime}) — cost against ranking benefit")
    print(f"  likelihood optimum is x1.0 (base_cp {fitted['base_cp']:.1f})")
    print(
        f"\n  {'mult':>6}{'base_cp':>10}{'held-out LL':>13}{'cost/nats':>11}"
        f"{'SF top3':>9}{'SWF top3':>10}{'margin':>9}{'centred':>9}"
    )
    for row in results:
        cost = baseline_ll - row["held_out_ll"]
        row["nats_cost"] = cost
        print(
            f"  {row['multiplier']:>6.1f}{row['base_cp']:>10.1f}"
            f"{row['held_out_ll']:>13.4f}{cost:>11.4f}"
            f"{row['stockfish_top3']:>9.1%}{row['swindlefish_top3']:>10.1%}"
            f"{row['margin']:>+9.1%}{row['centred_auc']:>9.3f}"
        )

    affordable = [r for r in results if r["nats_cost"] < MAX_NATS_COST]
    winners = [r for r in affordable if r["margin"] >= MARGIN_REQUIRED]
    best_margin = max(results, key=lambda r: r["margin"])

    print(
        f"\n  pre-registered read: margin >= {MARGIN_REQUIRED:+.0%} "
        f"at cost < {MAX_NATS_COST} nats/move"
    )
    print(
        f"  best margin anywhere on the curve: {best_margin['margin']:+.1%} "
        f"at x{best_margin['multiplier']} (cost {best_margin['nats_cost']:.4f} nats)"
    )

    if winners:
        pick = max(winners, key=lambda r: r["margin"])
        verdict = (
            f"ALIVE — x{pick['multiplier']} reaches {pick['margin']:+.1%} "
            f"at {pick['nats_cost']:.4f} nats; needs its own ADR and a re-run of Test 0"
        )
    elif best_margin["margin"] >= MARGIN_REQUIRED:
        verdict = (
            "TRADE EXISTS BUT COSTS TOO MUCH — the quantitative case for a better "
            "opponent model; this is when ChessMimic earns its dependency risk"
        )
    else:
        verdict = (
            "DEAD — no temperature reaches the margin at any cost. The move-level "
            "objective does not work at depth 1 over top-5 candidates."
        )
    print(f"\nVERDICT: {verdict}")

    summary = {
        "regime": args.regime,
        "fitted": fitted,
        "n_gate_positions": frame.height,
        "n_held_out_moves": len(held_out),
        "margin_required": MARGIN_REQUIRED,
        "max_nats_cost": MAX_NATS_COST,
        "results": results,
        "verdict": verdict,
        "cache_hits": cache.hits,
        "cache_misses": cache.misses,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
