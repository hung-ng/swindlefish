"""Score the frozen v6 candidate on the same monthly file as v5, without refitting."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import polars as pl
from december_v5 import LOCK, verify
from fit_classical_v6 import BUNDLE
from fit_classical_v6 import CAL as RISK_SCALE
from fit_mistake import OUTPUT
from fit_v3_gates import WORST_DECILE_BAR_PP, disagreement_check, reference_predictions
from fit_v6 import OUT, load
from mistake_rows import candidates, label
from rows_v6 import Search
from sample_v6 import CAL, ROOT, TRAIN, key
from validate_v5 import compare
from validate_v6 import analyse
from wasm_v6 import Wasm, risk

from swindlefish.winprob.mistake import features, value
from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v6 import forecasts, probability

FREEZE = Path("docs/v6-freeze.json")


def sample(f):
    # One of the randomly sampled positions per game, without preferring its opening.
    f = f.filter(~pl.col("flagged") & (pl.col("stm_legal_moves") > 1))
    return (
        f.with_columns(
            pl.Series(
                "pick", [key(f"risk:{s}:{p}") for s, p in f.select("site", "ply").iter_rows()]
            )
        )
        .sort("pick")
        .unique(subset="site", keep="first", maintain_order=True)
    )


def evaluate_risk(f):
    model = json.loads(OUTPUT.read_text())
    ref = json.loads(BUNDLE.read_text())["count"]
    scale = json.loads(RISK_SCALE.read_text())["count"]
    decisions = sample(f)
    rows = []
    predicted = []
    observed = []
    with Wasm() as search, Search(2) as judge:
        for row in decisions.iter_rows(named=True):
            moves = candidates(search, row["fen"], 12)
            pos, _ = features(row["fen"], moves, row)
            rows.append(pos)
            predicted.append(risk(model, row, moves))
            before, after = label(judge, row["fen"], row["played"], 10)
            observed.append(float(value(before) - value(after) > 0.05))
    base = probability(evaluate(ref, pl.DataFrame(rows)), scale)
    return compare(decisions, np.array(observed), base, np.array(predicted))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["rehearse", "december"])
    p.add_argument(
        "--risk",
        action="store_true",
        help="Also run the app's 20-line WASM search on one decision per game",
    )
    args = p.parse_args()
    pending = args.mode == "december"
    name = "d12-single-h16-n250-2026-12" if pending else "d12-single-h16-n40-o150-2026-11"
    out = ROOT / (args.mode + ("-risk" if args.risk else "") + ".json")
    if pending and out.exists():
        raise FileExistsError(out)
    lock = json.loads(FREEZE.read_text())
    verify(json.loads(LOCK.read_text()))
    verify(lock)
    if args.risk:
        verify({"files": lock["controls"]})
    file = Path("data/v5") / (name + ".parquet")
    if not file.is_file():
        raise SystemExit("Missing monthly positions. Run the v5 monthly comparison first.")
    f = pl.read_parquet(file)
    if f["site"].n_unique() != (2000 if pending else 320):
        raise ValueError("Incomplete monthly sample")
    previous = load([*TRAIN, CAL], games=True, columns=["site"])
    if not set(previous["site"]).isdisjoint(f["site"]):
        raise ValueError("Game seen in fitting")
    model = json.loads(OUT.read_text())
    old = json.loads(OUT.with_name("modelV5.json").read_text())
    result = analyse(f, pl.read_parquet(file.with_suffix(".turns.parquet")), model, old, "lichess")
    result["within_bar"] = result["calibration"]["v6"]["worst_pp"] <= WORST_DECILE_BAR_PP
    g = f.filter(~pl.col("flagged"))
    score = forecasts(model, g)[0]
    result["disagreement"] = {
        k: disagreement_check(g["site"].to_numpy(), g["result"].to_numpy(), score, q)
        for k, q in reference_predictions(g["eval_scalar"].to_numpy()).items()
    }
    result["frozen"] = lock
    if args.risk:
        result["mistakes_vs_count"] = evaluate_risk(f)
    out.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(out)


if __name__ == "__main__":
    main()
