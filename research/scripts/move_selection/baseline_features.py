"""Plan 005 follow-on — does the position-level signal beat a free baseline?

ADR 009 reported that practical score separates escapes from severity-matched
controls at AUC 0.820 in scramble, and ADR 010 named that the project's strongest
surviving finding. Before building on it, it has to beat the obvious alternatives.

Severity matching (ADR 007) equalised the groups on *evaluation* and deliberately on
nothing else. Clock was never matched — so this scores trivial features from the PGN
against the same samples, and then re-scores practical score *within* strata of
whichever feature turns out to compete, holding the confound fixed.

The result (ADR 011): clock advantage alone scores 0.808, and practical score's 0.822
falls to 0.626 once clock advantage is controlled for. A real signal survives, much
smaller than the headline.

Usage:
    uv run python research/scripts/move_selection/baseline_features.py --regime secondary \
        --data data/swindles_secondary.parquet
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from scripts.move_selection.scoring_study import add_scoring_arguments, load_sample
from swindlefish.cache import EvalCache
from swindlefish.engines.stockfish import StockfishEngine
from swindlefish.validation import ScoringPosition, auc, load_temperature_params
from swindlefish.winprob.model import FittedWinProb

# Features computable from the PGN alone, with no engine call. If one of these
# matches the scored pipeline, the pipeline is not earning its compute.
FREE_FEATURES: dict[str, object] = {
    "clock advantage": lambda r: r["stm_clock"] - r["opp_clock"],
    "stm_clock": lambda r: r["stm_clock"],
    "opp_clock": lambda r: r["opp_clock"],
    "pressure": lambda r: r["pressure"],
    "eval_cp": lambda r: float(r["eval_cp"]),
    "stm_rating": lambda r: float(r["stm_rating"]),
    "rating advantage": lambda r: float(r["stm_rating"] - r["opp_rating"]),
    "ply": lambda r: float(r.get("ply", 0)),
}

QUARTILES = (0.25, 0.5, 0.75)


def pooled_within_strata(rows: list[dict], value: str, stratify: str) -> tuple[float, list[dict]]:
    """AUC of ``value`` pooled across strata of ``stratify``.

    Pooling is weighted by each stratum's escape x control pair count, so a stratum
    contributes in proportion to the comparisons it actually supports.
    """
    ordered = sorted(row[stratify] for row in rows)
    if not ordered:
        return 0.5, []
    cuts = [ordered[int(q * (len(ordered) - 1))] for q in QUARTILES]

    buckets: dict[int, dict[str, list[float]]] = defaultdict(lambda: {"escape": [], "control": []})
    for row in rows:
        index = sum(row[stratify] > cut for cut in cuts)
        buckets[index][row["group"]].append(row[value])

    total = 0.0
    weight_sum = 0.0
    detail = []
    for index in sorted(buckets):
        escape = buckets[index]["escape"]
        control = buckets[index]["control"]
        weight = len(escape) * len(control)
        score = auc(escape, control)
        detail.append(
            {
                "stratum": index,
                "n_escape": len(escape),
                "n_control": len(control),
                "auc": score,
            }
        )
        total += score * weight
        weight_sum += weight
    return (total / weight_sum if weight_sum else 0.5), detail


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_scoring_arguments(parser, regime="secondary", data="data/swindles_secondary.parquet")
    parser.add_argument("--out", default="data/baseline_features.json")
    args = parser.parse_args()

    frame = load_sample(args)

    rows = frame.to_dicts()
    escapes = [row for row in rows if row["group"] == "escape"]
    controls = [row for row in rows if row["group"] == "control"]
    print(f"{args.regime}: {len(escapes)} escapes, {len(controls)} controls\n")

    print("FREE FEATURES — no engine call")
    free_auc: dict[str, float] = {}
    for name, extract in FREE_FEATURES.items():
        score = auc([extract(r) for r in escapes], [extract(r) for r in controls])
        free_auc[name] = score
        print(f"  {name:<20} AUC={score:.3f}")

    best_free = max(free_auc, key=free_auc.get)
    print(f"\n  strongest free feature: {best_free} ({free_auc[best_free]:.3f})")

    # Score the pipeline on the same rows so the comparison is like for like.
    winprob = FittedWinProb.load()
    params = load_temperature_params(Path(args.fit))
    print(f"\nscoring {len(rows)} positions (temperature {params})", file=sys.stderr)

    scored: list[dict] = []
    with EvalCache() as cache, StockfishEngine(cache=cache) as engine:
        for row in rows:
            position = ScoringPosition(row, engine, winprob, multipv=args.multipv, depth=args.depth)
            ranked = position.rank(args.top_k, params)
            if not ranked:
                continue
            scored.append(
                {
                    "group": row["group"],
                    "practical": statistics.fmean(item.practical_score for item in ranked),
                    "confound": FREE_FEATURES[best_free](row),
                }
            )

    practical_auc = auc(
        [r["practical"] for r in scored if r["group"] == "escape"],
        [r["practical"] for r in scored if r["group"] == "control"],
    )
    confound_auc = auc(
        [r["confound"] for r in scored if r["group"] == "escape"],
        [r["confound"] for r in scored if r["group"] == "control"],
    )

    pooled, detail = pooled_within_strata(scored, "practical", "confound")
    residual, _ = pooled_within_strata(scored, "confound", "confound")

    print(f"\nUNCONDITIONAL (n={len(scored)})")
    print(f"  practical score:        {practical_auc:.3f}")
    print(f"  {best_free:<22}  {confound_auc:.3f}")

    print(f"\nCONTROLLING FOR {best_free.upper()} — quartile strata")
    for entry in detail:
        print(
            f"  stratum {entry['stratum']}: "
            f"n={entry['n_escape']}/{entry['n_control']}  AUC={entry['auc']:.3f}"
        )
    print(f"  pooled practical score:  {pooled:.3f}")
    print(f"  pooled {best_free} (residual): {residual:.3f}")

    smaller = min(
        sum(r["group"] == "escape" for r in scored),
        sum(r["group"] == "control" for r in scored),
    )
    se = 0.5 / math.sqrt(smaller) if smaller else float("inf")
    sigma = (pooled - 0.5) / se if se else 0.0
    print(f"\n  rough SE at these counts: {se:.3f}")
    print(f"  pooled signal is {sigma:.1f} SE above chance")
    verdict = (
        "signal survives the confound"
        if pooled > residual and sigma >= 2.0
        else "signal does not survive the confound"
    )
    print(f"VERDICT: {verdict}")

    summary = {
        "regime": args.regime,
        "n": len(scored),
        "free_features": free_auc,
        "strongest_free_feature": best_free,
        "auc_practical": practical_auc,
        "auc_confound": confound_auc,
        "pooled_practical_within_strata": pooled,
        "pooled_confound_residual": residual,
        "strata": detail,
        "standard_error": se,
        "sigma_above_chance": sigma,
        "verdict": verdict,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
