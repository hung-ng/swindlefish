"""Run the pre-registered practical-scoring validation gate."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from scripts.move_selection.scoring_study import add_scoring_arguments, load_sample
from swindlefish.cache import EvalCache
from swindlefish.delta import delta
from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.validation import ScoringPosition, auc, load_temperature_params, top_three_rates
from swindlefish.winprob.model import FittedWinProb

TOP3_MARGIN_REQUIRED = 0.15
AUC_REQUIRED = 0.60


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_scoring_arguments(parser, regime="primary")
    parser.add_argument("--out", default="data/validation.json")
    args = parser.parse_args()

    frame = load_sample(args)

    counts = frame.group_by("group").len().to_dict(as_series=False)
    print(f"{args.regime}: {frame.height} positions {counts}", file=sys.stderr)
    winprob = FittedWinProb.load()
    temperature_params = load_temperature_params(Path(args.fit))
    print(f"temperature: {temperature_params}", file=sys.stderr)

    hits: list[tuple[bool, bool]] = []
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
            position = ScoringPosition(row, engine, winprob, multipv=args.multipv, depth=args.depth)
            ranked = position.rank(args.top_k, temperature_params)
            if not ranked:
                continue

            group = row["group"]
            if group == "escape":
                hits.append(position.top_three(ranked))

            best_practical = ranked[0].practical_score
            scores_by_group[group].append(best_practical)
            evals_by_group[group].append(float(row["eval_cp"]))
            deltas_by_group[group].append(delta(ranked, position.engine_best))
            # Best available trap in the position, matching how the Phase 1 probe
            # summarises it: a swindle-finder surfaces the best trap, not the mean.
            trap_ev_by_group[group].append(max(item.trap_ev for item in ranked))
            trap_mass_by_group[group].append(max(item.trap_mass for item in ranked))

            bucket = per_time_control.setdefault(row["time_control"], {"escape": [], "control": []})
            bucket[group].append(best_practical)

            if index % 25 == 0:
                rate = index / (time.monotonic() - started)
                remaining = (frame.height - index) / rate if rate else 0.0
                print(
                    f"  {index}/{frame.height} ({rate:.2f}/s, ~{remaining / 60:.0f} min left)",
                    file=sys.stderr,
                )

    sf_rate, practical_rate = top_three_rates(hits)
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
        "n_escapes_ranked": len(hits),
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
