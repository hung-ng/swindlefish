"""Compare the app's single-threaded WASM build with native Stockfish at depth 12."""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import polars as pl
from fit_mistake import NATIVE, SOURCE, build, combine, diagnostics, records
from fit_v6 import OUT, load
from mistake_rows import candidates
from rows_v6 import Search
from sample_v6 import ROOT, TEST, WINDOWS, key
from scipy.special import expit
from validate_v5 import compare

from swindlefish.engines.base import UCIEngine
from swindlefish.winprob.mistake import features, summary
from swindlefish.winprob.v5 import evaluate
from swindlefish.winprob.v6 import forecasts, probability

# Use the single-threaded worker entry point. The npm CLI calls the pthread API.
NODE = """
const factory = require("./app/node_modules/stockfish/src/stockfish-nnue-16-single.js");
const timer = setTimeout(() => process.exit(3), 60000);
factory()().then(sf => {
  sf.addMessageListener(line => { timer.refresh(); console.log(line); });
  require("node:readline").createInterface({input:process.stdin}).on("line", line => {
    if (line === "quit") process.exit();
    sf.onCustomMessage(line);
  }).on("close", () => process.exit());
});
"""
SAVED = ROOT / "wasm-search.json"


class Wasm(UCIEngine):
    def __init__(self):
        super().__init__(["node", "-e", NODE], {"Hash": "16", "MultiPV": "20"})


def search_window(index):
    path = ROOT / f"wasm-{index}.jsonl"
    if path.exists():
        return
    tmp = path.with_suffix(".partial")
    games = (SOURCE / f"test-{TEST}-{index}.jsonl").read_text().splitlines()[:100]
    with Wasm() as engine, tmp.open("w") as out:
        for raw in games:
            row = json.loads(raw)
            moves = candidates(engine, row["fen"], 12)
            print(
                json.dumps(dict(site=row["site"], fen=row["fen"], moves=moves)),
                file=out,
                flush=True,
            )
    tmp.replace(path)
    print(path, len(games), flush=True)


def sample():
    frame = load([TEST], folder=ROOT / "d12-k10-n100", windows=4)
    f = frame.filter(~pl.col("flagged") & (pl.col("stm_legal_moves") > 1))
    f = f.with_columns(pl.Series("shuffle", [key("wasm:" + s) for s in f["fen"]]))
    return f.sort("shuffle").unique(subset="site", keep="first", maintain_order=True).head(48)


def search():
    saved = []
    with Wasm() as wasm, Search(16) as native:
        native.send("setoption name MultiPV value 20")
        for fen in sample()["fen"]:
            a = candidates(native, fen, 12)
            b = candidates(wasm, fen, 12)
            saved.append(dict(fen=fen, native=a, wasm=b))
            print(len(saved), a[0] == b[0], flush=True)
    SAVED.write_text(json.dumps(saved))


def risk(model, row, moves):
    pos, choices = features(row["fen"], moves, row)
    odds = expit(evaluate(model["policy"], pl.DataFrame(choices)))
    pos.update(summary([c["loss"] for c in choices], odds.tolist()))
    return probability(evaluate(model["risk"], pl.DataFrame([pos])), model["calibration"])[0]


def window_results(model):
    bundle = json.loads((ROOT / "risk-models.json").read_text())
    weights = json.loads((ROOT / "risk-calibration.json").read_text())["cal12"]
    raw = [
        json.loads(line)
        for i in range(WINDOWS)
        for line in (ROOT / f"wasm-{i}.jsonl").read_text().splitlines()
    ]
    native = list(records("test12"))
    deployed = []
    top = []
    for source, app in zip(native, raw, strict=True):
        if source["site"] != app["site"] or source["fen"] != app["fen"]:
            raise ValueError("Unmatched WASM position")
        top.append(source["moves"][0][0] == app["moves"][0][0])
        # No Maia probabilities enter either compact browser policy.
        deployed.append(source | app | dict(maia=[0.0] * len(app["moves"])))
    pos, choices = build(deployed)
    preds = {}
    for name in ["count", "board", "human", "compact"]:
        extended = pos
        if name in ("human", "compact"):
            policy = model["policy"] if name == "compact" else bundle["human_policy"]
            extended = combine(pos, choices, expit(evaluate(policy, choices)))
        estimator = model["risk"] if name == "compact" else bundle[name]
        scale = model["calibration"] if name == "compact" else weights[name]
        preds[name] = probability(evaluate(estimator, extended), scale)
    ref, moves = build(native)
    ref = combine(ref, moves, expit(evaluate(model["policy"], moves)))
    original = probability(evaluate(model["risk"], ref), model["calibration"])
    change = np.abs(original - preds["compact"])
    out = dict(
        top_match=int(sum(top)),
        n=len(top),
        mean_risk_change=change.mean(),
        over_ten_points=int((change > 0.10).sum()),
    )
    for label in ("drop", "deep_drop"):
        y = (pos[label].to_numpy() > 0.05).astype(float)
        out[label] = {
            k: compare(pos, y, preds["count"], v) | diagnostics(y, v) for k, v in preds.items()
        }
        out[label]["vs_native"] = compare(pos, y, original, preds["compact"])
        out[label]["vs_human"] = compare(pos, y, preds["human"], preds["compact"])
        out[label]["vs_board"] = compare(pos, y, preds["board"], preds["compact"])
    return out


def test():
    model = json.loads(NATIVE.read_text())
    board = json.loads(OUT.read_text())
    saved = json.loads(SAVED.read_text())
    f = sample()
    q = []
    exact = top = 0
    for row, pair in zip(f.iter_rows(named=True), saved, strict=True):
        if row["fen"] != pair["fen"]:
            raise ValueError("Position mismatch")
        a, b = pair["native"], pair["wasm"]
        top += a[0][0] == b[0][0]
        exact += a == b
        q.append(abs(risk(model, row, a) - risk(model, row, b)))
    single = forecasts(board, f)[0]
    # Compare current non-mate evaluations while keeping the preceding history fixed.
    cp = np.array([max(c for _, c in p["wasm"]) for p in saved])
    clean = (np.abs(cp) < 10000) & (f["is_mate"].to_numpy() == 0)
    multi = forecasts(board, f.with_columns(pl.Series("ev_cp", np.clip(cp, -1000, 1000))))[0]
    change = np.abs(single[clean] - multi[clean])
    out = dict(
        positions=len(f),
        top_match=top,
        all_match=exact,
        mean_risk_change=np.mean(q),
        max_risk_change=max(q),
        nonmates=len(change),
        mean_score_change=np.mean(change),
        max_score_change=max(change),
    )
    print(out)
    out["heldout"] = window_results(model)
    (ROOT / "wasm-results.json").write_text(json.dumps(out, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=["search", "test", "windows"])
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    if args.stage == "windows":
        with ThreadPoolExecutor(args.workers) as pool:
            list(pool.map(search_window, range(WINDOWS)))
    elif args.stage == "search":
        search()
    else:
        test()
