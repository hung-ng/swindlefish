"""Run the pre-registered practical-scoring validation gate."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import chess
import polars as pl

from swindlefish.cache import EvalCache
from swindlefish.delta import delta
from swindlefish.engines.stockfish import DEFAULT_MULTIPV, StockfishEngine
from swindlefish.opponent import (
    BASE_TEMPERATURE_CP,
    DEFAULT_TOP_K,
    RATING_SLOPE,
    SCRAMBLE_GAIN,
    StockfishNoise,
)
from swindlefish.scoring import GameContext, rank_moves
from swindlefish.winprob.model import FittedWinProb

TOP3_MARGIN_REQUIRED = 0.15
AUC_REQUIRED = 0.60

PRIMARY_MIN_PRESSURE = 0.5
PRIMARY_MIN_CLOCK_SECONDS = 120.0
SECONDARY_MAX_PRESSURE = 0.1

DEFAULT_FIT_PATH = "data/temperature_fit.json"


def load_temperature_params(path: Path) -> dict[str, float]:
    """Fitted softmax parameters, falling back to the hand-set defaults.

    ADR 006 fitted these on held-out human moves; running the gate on the hand-set
    values would test a model the project has already superseded.
    """
    defaults = {
        "base_cp": BASE_TEMPERATURE_CP,
        "rating_slope": RATING_SLOPE,
        "scramble_gain": SCRAMBLE_GAIN,
    }
    if not path.exists():
        print(f"{path} not found — using hand-set temperature", file=sys.stderr)
        return defaults
    stored = json.loads(path.read_text())["fitted"]
    return {key: float(stored[key]) for key in defaults}


def auc(positive: list[float], negative: list[float]) -> float:
    """Probability a random positive value outranks a random negative value."""
    if not positive or not negative:
        return 0.5
    wins = 0.0
    for positive_value in positive:
        for negative_value in negative:
            if positive_value > negative_value:
                wins += 1.0
            elif positive_value == negative_value:
                wins += 0.5
    return wins / (len(positive) * len(negative))


def select(frame: pl.DataFrame, regime: str) -> pl.DataFrame:
    """Select the clock regime whose opponent-model validity is being tested."""
    if regime == "primary":
        return frame.filter(
            (pl.col("pressure") > PRIMARY_MIN_PRESSURE)
            & (pl.col("stm_clock") > PRIMARY_MIN_CLOCK_SECONDS)
        )
    if regime == "secondary":
        return frame.filter(pl.col("pressure") < SECONDARY_MAX_PRESSURE)
    raise ValueError(f"unknown regime {regime!r}")


def limit_per_group(frame: pl.DataFrame, limit: int | None) -> pl.DataFrame:
    """Limit without dropping controls merely because escapes are stored first."""
    if limit is None:
        return frame
    groups = [
        frame.filter(pl.col("group") == group).head(limit)
        for group in ("escape", "control")
    ]
    return pl.concat(groups) if groups else frame.head(0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data/swindles.parquet")
    parser.add_argument("--regime", choices=("primary", "secondary"), default="primary")
    parser.add_argument("--multipv", type=int, default=DEFAULT_MULTIPV)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--depth", type=int, default=12)
    parser.add_argument("--limit", type=int, default=None, help="maximum rows per group")
    parser.add_argument("--fit", default=DEFAULT_FIT_PATH)
    parser.add_argument("--out", default="data/validation.json")
    args = parser.parse_args()

    path = Path(args.data)
    if not path.exists():
        raise SystemExit(f"{path} not found — run scripts/sample_swindles.py first")

    frame = limit_per_group(select(pl.read_parquet(path), args.regime), args.limit)
    if frame.height == 0:
        raise SystemExit(f"no positions match the {args.regime} regime")

    counts = frame.group_by("group").len().to_dict(as_series=False)
    print(f"{args.regime}: {frame.height} positions {counts}", file=sys.stderr)
    winprob = FittedWinProb.load()
    temperature_params = load_temperature_params(Path(args.fit))
    print(f"temperature: {temperature_params}", file=sys.stderr)

    sf_escape_hits: list[int] = []
    practical_escape_hits: list[int] = []
    scores_by_group: dict[str, list[float]] = {"escape": [], "control": []}
    evals_by_group: dict[str, list[float]] = {"escape": [], "control": []}
    deltas_by_group: dict[str, list[float]] = {"escape": [], "control": []}
    # ADR 005's probability-weighted trap metrics. They were shown to *move* when the
    # reply support widened; whether they *discriminate* is what this run tests.
    trap_ev_by_group: dict[str, list[float]] = {"escape": [], "control": []}
    trap_mass_by_group: dict[str, list[float]] = {"escape": [], "control": []}
    per_time_control: dict[str, dict[str, list[float]]] = {}
    started = time.monotonic()

    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        for index, row in enumerate(frame.iter_rows(named=True), start=1):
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
                depth=args.depth,
                **temperature_params,
            )

            engine_candidates = engine.candidates(
                board, multipv=args.multipv, depth=args.depth
            )
            ranked = rank_moves(
                board,
                ctx,
                engine=engine,
                opponent=opponent,
                winprob=winprob,
                multipv=args.multipv,
                top_k=args.top_k,
                depth=args.depth,
            )
            if not engine_candidates or not ranked:
                continue

            group = row["group"]
            if group == "escape":
                engine_moves = [move for move, _ in engine_candidates]
                sf_escape_hits.append(int(played in engine_moves[:3]))
                practical_escape_hits.append(int(played in [item.move for item in ranked[:3]]))

            best_practical = ranked[0].practical_score
            scores_by_group[group].append(best_practical)
            evals_by_group[group].append(float(row["eval_cp"]))
            deltas_by_group[group].append(delta(ranked, engine_candidates[0][0]))
            # Best available trap in the position, matching how the Phase 1 probe
            # summarises it: a swindle-finder surfaces the best trap, not the mean.
            trap_ev_by_group[group].append(max(item.trap_ev for item in ranked))
            trap_mass_by_group[group].append(max(item.trap_mass for item in ranked))

            bucket = per_time_control.setdefault(
                row["time_control"], {"escape": [], "control": []}
            )
            bucket[group].append(best_practical)

            if index % 25 == 0:
                rate = index / (time.monotonic() - started)
                remaining = (frame.height - index) / rate if rate else 0.0
                print(
                    f"  {index}/{frame.height} ({rate:.2f}/s, "
                    f"~{remaining / 60:.0f} min left)",
                    file=sys.stderr,
                )

    n_escape = len(practical_escape_hits)
    sf_rate = sum(sf_escape_hits) / n_escape if n_escape else 0.0
    practical_rate = sum(practical_escape_hits) / n_escape if n_escape else 0.0
    margin = practical_rate - sf_rate
    practical_auc = auc(scores_by_group["escape"], scores_by_group["control"])
    stockfish_auc = auc(evals_by_group["escape"], evals_by_group["control"])
    delta_auc = auc(deltas_by_group["escape"], deltas_by_group["control"])
    trap_ev_auc = auc(trap_ev_by_group["escape"], trap_ev_by_group["control"])
    trap_mass_auc = auc(trap_mass_by_group["escape"], trap_mass_by_group["control"])

    print(f"TEST 1 ({args.regime}) — practical scoring vs engine ranking")
    print(f"  scored positions: {sum(len(v) for v in scores_by_group.values())}")
    print(f"  escape top-3, stockfish:   {sf_rate:7.1%}")
    print(f"  escape top-3, swindlefish: {practical_rate:7.1%}")
    print(f"  margin:                    {margin:+7.1%}")
    print(f"  AUC, practical score:      {practical_auc:7.3f}")
    print(f"  AUC, delta uplift:         {delta_auc:7.3f}")
    print(f"  AUC, trap_ev:              {trap_ev_auc:7.3f}")
    print(f"  AUC, trap_mass:            {trap_mass_auc:7.3f}")
    print(f"  AUC, stockfish eval:       {stockfish_auc:7.3f}  (matched: expect ~0.500)")

    for time_control, groups in sorted(per_time_control.items()):
        count = len(groups["escape"]) + len(groups["control"])
        if count >= 20:
            print(
                f"  {time_control:<10} AUC={auc(groups['escape'], groups['control']):.3f} "
                f"(n={count})"
            )

    passed = margin >= TOP3_MARGIN_REQUIRED and practical_auc >= AUC_REQUIRED
    if args.regime == "primary":
        print(f"PRIMARY GATE: {'PASS' if passed else 'FAIL'}")
    else:
        print("SECONDARY: exploratory; no pass/fail attached")

    summary = {
        "regime": args.regime,
        "n": sum(len(values) for values in scores_by_group.values()),
        "n_escapes_ranked": n_escape,
        "stockfish_top3": sf_rate,
        "swindlefish_top3": practical_rate,
        "margin": margin,
        "auc_practical": practical_auc,
        "auc_delta": delta_auc,
        "auc_trap_ev": trap_ev_auc,
        "auc_trap_mass": trap_mass_auc,
        "auc_stockfish": stockfish_auc,
        "temperature": temperature_params,
        "passed": passed if args.regime == "primary" else None,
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
